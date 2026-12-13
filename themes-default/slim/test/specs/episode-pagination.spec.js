import Vuex, { Store } from 'vuex';
import { createLocalVue } from '@vue/test-utils';
import shows from '../../src/store/modules/shows';

const showSlug = 'tmdb30983';
const makeEpisodes = count => Array.from({ length: count }, (_, index) => ({
    slug: `s01e${index + 1}`, season: 1, episode: index + 1, title: `Episode ${index + 1}`
}));

describe('Episode pagination', () => {
    let store;
    let get;
    const cachedSeasons = () => store.getters.getShowById(showSlug).seasons;
    const respond = episodes => {
        get.mockImplementation((url, { params }) => Promise.resolve({
            data: episodes.slice(((params.page || 1) - 1) * params.limit, (params.page || 1) * params.limit),
            headers: { 'x-pagination-total': String(Math.ceil(episodes.length / params.limit)) }
        }));
    };

    beforeEach(() => {
        const localVue = createLocalVue();
        localVue.use(Vuex);
        jest.spyOn(console, 'log').mockImplementation(() => {});
        get = jest.fn();
        store = new Store({
            state: { auth: { client: { api: { get } } } },
            modules: {
                shows: {
                    ...shows,
                    state: { shows: [{ id: { slug: showSlug }, seasons: [] }] }
                }
            }
        });
    });

    afterEach(() => jest.restoreAllMocks());

    it.each([0, 1, 999, 1000, 1001, 2000, 2080])('loads all %i episodes', async count => {
        const episodes = makeEpisodes(count);
        respond(episodes);
        await store.dispatch('getEpisodes', { showSlug, season: 1 });
        expect(cachedSeasons()).toEqual(count ? [{
            season: 1, children: episodes, html: false, mode: 'span', label: 1
        }] : []);
        expect(get).toHaveBeenCalledTimes(Math.max(1, Math.ceil(count / 1000)));
        for (let page = 2; page <= Math.ceil(count / 1000); page++) {
            expect(get).toHaveBeenNthCalledWith(page, `/series/${showSlug}/episodes`, {
                params: { limit: 1000, season: 1, page }
            });
        }
    });

    it.each([undefined, 0])('preserves the season filter %s on every page', async season => {
        const episodes = makeEpisodes(1001).map(episode => ({ ...episode, season: 0 }));
        respond(episodes);
        await store.dispatch('getEpisodes', { showSlug, season });
        const filter = season === undefined ? {} : { season };
        expect(get).toHaveBeenNthCalledWith(2, '/series/tmdb30983/episodes', {
            params: { limit: 1000, ...filter, page: 2 }
        });
        expect(cachedSeasons()).toEqual([{
            season: 0, children: episodes, html: false, mode: 'span', label: 1
        }]);
    });

    it('preserves cached rows after a later page fails and allows retry', async () => {
        const original = makeEpisodes(1);
        respond(original);
        await store.dispatch('getEpisodes', { showSlug, season: 1 });
        const episodes = makeEpisodes(1001).map(episode => ({ ...episode, title: 'Updated' }));
        respond(episodes);
        const firstPage = get.getMockImplementation();
        get.mockImplementation((url, options) => options.params.page === 2 ?
            Promise.reject(new Error('Page failed')) : firstPage(url, options));
        await expect(store.dispatch('getEpisodes', { showSlug, season: 1 })).rejects.toThrow('Page failed');
        expect(cachedSeasons()[0].children).toEqual(original);
        respond(episodes);
        await store.dispatch('getEpisodes', { showSlug, season: 1 });
        expect(cachedSeasons()[0].children).toEqual(episodes);
    });

    it('does not publish partial results or overwrite a newer request', async () => {
        let finishPage;
        respond(makeEpisodes(1001));
        const firstPage = get.getMockImplementation();
        get.mockImplementation((url, options) => options.params.page === 2 ?
            new Promise(resolve => {
                finishPage = resolve;
            }) : firstPage(url, options));
        const oldRequest = store.dispatch('getEpisodes', { showSlug, season: 1 });
        await Promise.resolve();
        await Promise.resolve();
        expect(cachedSeasons()).toEqual([]);
        const fresh = makeEpisodes(1).map(episode => ({ ...episode, title: 'Fresh' }));
        respond(fresh);
        await store.dispatch('getEpisodes', { showSlug, season: 1 });
        finishPage({ data: makeEpisodes(1001).slice(1000), headers: {} });
        await expect(oldRequest).resolves.toBe(false);
        expect(cachedSeasons()[0].children).toEqual(fresh);
    });
});
