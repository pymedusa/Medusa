import Vuex, { Store } from 'vuex';
import { createLocalVue, shallowMount } from '@vue/test-utils';
import ManageSearches from '../../src/components/manage-searches.vue';

describe('Scene exception refresh history', () => {
    let localVue;
    let wrapper;
    let get;
    let post;

    const flush = async () => {
        await Promise.resolve();
        await localVue.nextTick();
        await Promise.resolve();
        await localVue.nextTick();
    };

    const mount = async data => {
        localVue = createLocalVue();
        localVue.use(Vuex);
        get = jest.fn().mockResolvedValue({ data });
        post = jest.fn().mockResolvedValue({});
        const store = new Store({
            state: {
                config: { general: { themeName: 'light' }, system: { schedulers: [] }, subtitles: {}, search: {} },
                queue: { queueitems: [] },
                auth: { client: { api: { get, post } } }
            },
            getters: { getQueueItemsByName: () => () => [] }
        });
        wrapper = shallowMount(ManageSearches, { localVue, store });
        await flush();
    };

    const rows = () => wrapper.findAll('ul.simpleList').at(0).findAll('li').wrappers.map(row => row.text());

    afterEach(() => {
        if (wrapper) {
            wrapper.destroy();
        }
    });

    it('shows never refreshed for all sources on an empty history', async () => {
        await mount(['local', 'xem', 'anidb'].map(id => ({ id, lastRefresh: 0 })));

        expect(get).toHaveBeenCalledWith('alias-source');
        expect(rows()).toHaveLength(3);
        expect(rows().every(text => text.includes('Never refreshed'))).toBe(true);
        expect(wrapper.text()).not.toContain('1970');
        expect(wrapper.vm.sceneRefresh.inProgress).toBe(false);
    });

    it('shows recorded dates alongside sources without a refresh', async () => {
        const timestamp = 1700000000;
        await mount([
            { id: 'local', lastRefresh: timestamp },
            { id: 'xem', lastRefresh: 0 },
            { id: 'anidb', lastRefresh: null }
        ]);

        expect(rows()[0]).toContain(new Date(timestamp * 1000).toLocaleDateString());
        expect(rows()[1]).toContain('Never refreshed');
        expect(rows()[2]).toContain('Never refreshed');
    });

    it('handles a source omitted from the response', async () => {
        await mount([{ id: 'local', lastRefresh: 1700000000 }]);

        expect(rows()).toHaveLength(3);
        expect(rows()[1]).toContain('Never refreshed');
        expect(rows()[2]).toContain('Never refreshed');
        expect(wrapper.vm.sceneRefresh.inProgress).toBe(false);
    });

    it('replaces never refreshed with the dates returned after a forced refresh', async () => {
        await mount(['local', 'xem', 'anidb'].map(id => ({ id, lastRefresh: 0 })));
        const timestamp = 1700000000;
        get.mockResolvedValue({ data: ['local', 'xem', 'anidb'].map(id => ({ id, lastRefresh: timestamp })) });

        wrapper.vm.forceSceneExceptionRefresh();
        await flush();

        expect(post).toHaveBeenCalledWith('alias-source/all/operation', { type: 'REFRESH' }, { timeout: 60000 });
        expect(rows().every(text => text.includes(new Date(timestamp * 1000).toLocaleDateString()))).toBe(true);
        expect(wrapper.text()).not.toContain('Never refreshed');
        expect(wrapper.vm.sceneRefresh.inProgress).toBe(false);
    });
});
