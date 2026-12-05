import { createLocalVue, mount } from '@vue/test-utils';
import VueRouter from 'vue-router';
import Movies from '../../src/components/movies.vue';
import MoviePoster from '../../src/components/movie-poster.vue';

const flush = () => new Promise(resolve => setImmediate(resolve));
const candidate = { tmdbId: 550, title: 'Fight Club', year: 1999, overview: 'A movie.', releases: [], posterUrl: null };
const movie = {
    id: 'movie-uuid', metadata: candidate, monitored: false, libraryRoot: '/movies',
    quality: { allowed: [512], cutoff: null }, file: null, state: 'missing', downloads: []
};
const config = { configured: true, roots: ['/movies'], qualities: [{ id: 512, name: '1080p BluRay' }, { id: 256, name: '720p BluRay' }] };
const button = (wrapper, label) => wrapper.findAll('button').wrappers.find(item => item.text() === label);

describe('Movie management', () => {
    let api;
    let push;
    let wrapper;
    const open = async (name, id) => {
        const localVue = createLocalVue();
        localVue.use(VueRouter);
        const router = new VueRouter({ mode: 'abstract', routes: [
            { name: 'movies', path: '/movies' }, { name: 'addMovie', path: '/movies/add' }, { name: 'movie', path: '/movies/:movieId' }
        ] });
        await router.push({ name, params: { movieId: id } });
        push = jest.spyOn(router, 'push').mockResolvedValue();
        wrapper = mount(Movies, {
            localVue,
            router,
            mocks: {
                $store: { state: { auth: { client: { api } } } }
            },
            stubs: { AppLink: { template: '<a><slot /></a>' } }
        });
        await flush();
    };

    beforeEach(() => {
        push = jest.fn();
        api = {
            get: jest.fn(url => {
                const responses = { 'movies/config': config, 'movies/search': [candidate], movies: { results: [movie], total: 1 } };
                return Promise.resolve({ data: responses[url] || movie });
            }),
            post: jest.fn(() => Promise.resolve({ data: movie })),
            patch: jest.fn(() => Promise.resolve({ data: { ...movie, monitored: true } })),
            delete: jest.fn(() => Promise.resolve({ data: null }))
        };
    });

    afterEach(() => {
        if (wrapper) {
            wrapper.destroy();
        }
    });

    it('searches, explicitly selects, and adds with labelled library preferences', async () => {
        await open('addMovie');
        await wrapper.find('#movie-query').setValue('Fight Club');
        await button(wrapper, 'Search metadata').trigger('submit');
        await flush();
        expect(api.get).toHaveBeenCalledWith('movies/search', { params: { title: 'Fight Club', year: undefined, page: 1 } });
        expect(api.post).not.toHaveBeenCalled();
        await button(wrapper, 'Select Fight Club').trigger('click');
        expect(wrapper.find('#movie-quality-512').element.checked).toBe(true);
        expect(wrapper.find('#movie-quality-256').element.checked).toBe(false);
        await wrapper.find('#movie-root').setValue('/movies');
        await wrapper.find('#movie-monitored').setChecked();
        await wrapper.find({ ref: 'addForm' }).trigger('submit');
        await flush();
        expect(api.post).toHaveBeenCalledWith('movies', {
            tmdbId: 550,
            settings: { monitored: true, libraryRoot: '/movies', quality: { allowed: [512], cutoff: null } }
        });
        expect(push).toHaveBeenCalledWith({ name: 'movie', params: { movieId: 'movie-uuid' } });
        expect(wrapper.find('label[for="movie-root"]').text()).toContain('folder');
    });

    it('shows duplicate-add errors and keeps the selection for correction', async () => {
        api.post.mockRejectedValue({ response: { status: 409, data: { error: 'This movie is already in your library' } } });
        await open('addMovie');
        await wrapper.vm.search(1);
        await button(wrapper, 'Select Fight Club').trigger('click');
        await wrapper.find({ ref: 'addForm' }).trigger('submit');
        await flush();
        expect(wrapper.find('[role="alert"]').text()).toContain('already in your library');
        expect(wrapper.find('#movie-root').exists()).toBe(true);
        expect(push).not.toHaveBeenCalled();
    });

    it('saves edited preferences and refreshes metadata without losing unsaved form values', async () => {
        await open('movie', 'movie-uuid');
        await wrapper.find('#movie-monitored').setChecked();
        await button(wrapper, 'Save preferences').trigger('submit');
        await flush();
        expect(api.patch).toHaveBeenCalledWith('movies/movie-uuid', { monitored: true, libraryRoot: '/movies', quality: { allowed: [512], cutoff: null } });
        expect(wrapper.find('[role="status"]').text()).toContain('saved');
        await wrapper.find('#movie-root').setValue('/unsaved');
        await button(wrapper, 'Refresh metadata').trigger('click');
        await flush();
        expect(wrapper.find('#movie-root').element.value).toBe('/unsaved');
        expect(api.post).toHaveBeenCalledWith('movies/movie-uuid', { action: 'refresh' });
    });

    it('requires explicit removal confirmation and keeps files', async () => {
        await open('movie', 'movie-uuid');
        await button(wrapper, 'Remove from library…').trigger('click');
        expect(wrapper.find('[aria-label="Confirm movie removal"]').text()).toContain('files will stay on disk');
        expect(api.delete).not.toHaveBeenCalled();
        await button(wrapper, 'Cancel').trigger('click');
        expect(api.delete).not.toHaveBeenCalled();
        await button(wrapper, 'Remove from library…').trigger('click');
        await button(wrapper, 'Remove movie, keep files').trigger('click');
        await flush();
        expect(api.delete).toHaveBeenCalledWith('movies/movie-uuid');
        expect(push).toHaveBeenCalledWith({ name: 'movies' });
    });

    it('does not navigate after a pending add completes on an unmounted page', async () => {
        let resolveAdd;
        api.post.mockImplementation(() => new Promise(resolve => {
            resolveAdd = resolve;
        }));
        await open('addMovie');
        await wrapper.vm.search(1);
        await button(wrapper, 'Select Fight Club').trigger('click');
        await wrapper.find({ ref: 'addForm' }).trigger('submit');
        wrapper.destroy();
        resolveAdd({ data: movie });
        await flush();
        expect(push).not.toHaveBeenCalled();
    });

    it('keeps loading failures visible and allows a retry', async () => {
        api.get.mockRejectedValueOnce(new Error('offline'));
        await open('movies');
        expect(wrapper.find('[role="alert"]').text()).toContain('Check the connection');
        await button(wrapper, 'Retry loading').trigger('click');
        await flush();
        expect(wrapper.find('[aria-label="Movie library"]').text()).toContain('Fight Club');
        expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    });

    it('clears the entered credential and reports saved configuration without echoing it', async () => {
        api.patch.mockResolvedValue({ data: { configured: true } });
        await open('addMovie');
        await button(wrapper, 'Metadata settings').trigger('click');
        await wrapper.find('#movie-token').setValue('my-secret-token');
        await button(wrapper, 'Save token').trigger('submit');
        await flush();
        expect(api.patch).toHaveBeenCalledWith('movies/config', { accessToken: 'my-secret-token' });
        expect(wrapper.find('#movie-token').element.value).toBe('');
        expect(wrapper.text()).not.toContain('my-secret-token');
    });

    it('clears a cutoff when its allowed quality is deselected', async () => {
        await open('movie', 'movie-uuid');
        await wrapper.find('#movie-cutoff').setValue('512');
        await wrapper.find('#movie-quality-512').setChecked(false);
        await wrapper.find('#movie-quality-256').setChecked(true);
        expect(wrapper.vm.settings.quality).toEqual({ allowed: [256], cutoff: null });
    });

    it('removes old candidates after a new metadata search fails', async () => {
        await open('addMovie');
        await wrapper.vm.search(1);
        expect(wrapper.find('[aria-label="Movie search results"]').exists()).toBe(true);
        api.get.mockRejectedValueOnce({ response: { data: { error: 'Metadata unavailable' } } });
        await wrapper.vm.search(1);
        await flush();
        expect(wrapper.find('[aria-label="Movie search results"]').exists()).toBe(false);
        expect(wrapper.find('[role="alert"]').text()).toBe('Metadata unavailable');
    });

    it('keeps a poster placeholder when artwork fails and retries a new image', async () => {
        wrapper = mount(MoviePoster, { propsData: { src: '/unavailable-poster.jpg' } });
        await wrapper.find('img').trigger('error');
        expect(wrapper.find('img').exists()).toBe(false);
        expect(wrapper.text()).toContain('No poster available');
        await wrapper.setProps({ src: '/replacement-poster.jpg' });
        expect(wrapper.find('img').attributes('src')).toBe('/replacement-poster.jpg');
    });

    it('prevents saving an empty quality selection and keeps settings behind their control', async () => {
        await open('movie', 'movie-uuid');
        expect(wrapper.find('#movie-token').exists()).toBe(false);
        await wrapper.find('#movie-quality-512').setChecked(false);
        expect(button(wrapper, 'Save preferences').element.disabled).toBe(true);
        expect(wrapper.find('[role="alert"]').text()).toContain('Choose at least one quality');
        await wrapper.find('#movie-quality-256').setChecked(true);
        expect(button(wrapper, 'Save preferences').element.disabled).toBe(false);
    });
});
