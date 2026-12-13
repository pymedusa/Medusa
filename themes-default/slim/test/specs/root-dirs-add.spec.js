import Vuex, { Store } from 'vuex';
import { createLocalVue, mount } from '@vue/test-utils';
import RootDirs from '../../src/components/root-dirs.vue';
import general from '../../src/store/modules/config/general';

describe('Root directory additions', () => {
    let wrapper;
    let store;
    let patch;
    let choosePath;
    let originalBrowser;

    beforeEach(() => {
        originalBrowser = $.fn.nFileBrowser;
        $.fn.nFileBrowser = callback => {
            choosePath = callback;
        };
    });

    afterEach(() => {
        if (wrapper) {
            wrapper.destroy();
        }
        $.fn.nFileBrowser = originalBrowser;
    });

    const render = rootDirs => {
        const localVue = createLocalVue();
        localVue.use(Vuex);
        patch = jest.fn().mockResolvedValue({});
        store = new Store({
            state: {
                config: { general: { rootDirs } },
                auth: { client: { api: { patch } } }
            },
            actions: { setConfig: general.actions.setConfig }
        });
        wrapper = mount(RootDirs, { localVue, store });
    };

    const add = async path => {
        await wrapper.findAll('button').at(0).trigger('click');
        choosePath(path);
        await wrapper.vm.$nextTick();
    };

    const paths = () => wrapper.findAll('option').wrappers.map(option => option.element.value);

    test.each(['/media/TV', 'C:\\TV', '\\\\server\\TV'])(
        'choosing the selected root %s repeatedly does not duplicate or save it', async path => {
            render(['0', path]);

            await add(path);
            await add(path);

            expect(paths()).toEqual([path]);
            expect(wrapper.vm.selectedRootDir).toBe(path);
            expect(wrapper.vm.defaultRootDir).toBe(path);
            expect(patch).not.toHaveBeenCalled();
        }
    );

    test('choosing another existing root selects it without changing the default or saving', async () => {
        render(['0', '/media/TV', '/media/Anime']);

        await add('/media/Anime');
        await add('/media/Anime');

        expect(paths()).toEqual(['/media/TV', '/media/Anime']);
        expect(wrapper.find('select').element.value).toBe('/media/Anime');
        expect(wrapper.vm.defaultRootDir).toBe('/media/TV');
        expect(patch).not.toHaveBeenCalled();
    });

    test('the first root survives a config reload, deletion and re-addition without duplicates', async () => {
        render([]);
        await add('/media/TV');
        expect(patch.mock.calls).toEqual([['config/main', { rootDirs: ['0', '/media/TV'] }]]);
        store.state.config.general.rootDirs = patch.mock.calls[0][1].rootDirs.slice();
        await wrapper.vm.$nextTick();

        await add('/media/TV');
        expect(paths()).toEqual(['/media/TV']);
        expect(patch).toHaveBeenCalledTimes(1);

        await wrapper.findAll('button').at(2).trigger('click');
        expect(paths()).toEqual([]);
        expect(patch.mock.calls[1]).toEqual(['config/main', { rootDirs: [] }]);
        store.state.config.general.rootDirs = [];
        await wrapper.vm.$nextTick();

        await add('/media/TV');
        await add('/media/TV');
        expect(paths()).toEqual(['/media/TV']);
        expect(wrapper.vm.defaultRootDir).toBe('/media/TV');
        expect(patch.mock.calls).toEqual([
            ['config/main', { rootDirs: ['0', '/media/TV'] }],
            ['config/main', { rootDirs: [] }],
            ['config/main', { rootDirs: ['0', '/media/TV'] }]
        ]);
    });

    test('adding a different root preserves the selected and default root', async () => {
        render(['1', '/media/TV', '/media/Anime']);

        await add('/media/Documentaries');

        expect(paths()).toEqual(['/media/TV', '/media/Anime', '/media/Documentaries']);
        expect(wrapper.vm.selectedRootDir).toBe('/media/Anime');
        expect(wrapper.vm.defaultRootDir).toBe('/media/Anime');
        expect(patch.mock.calls).toEqual([
            ['config/main', { rootDirs: ['1', '/media/TV', '/media/Anime', '/media/Documentaries'] }]
        ]);
    });

    test('an empty browser choice leaves the roots unchanged', async () => {
        render(['0', '/media/TV']);

        await add('');

        expect(paths()).toEqual(['/media/TV']);
        expect(patch).not.toHaveBeenCalled();
    });
});
