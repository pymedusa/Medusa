import Vuex, { Store } from 'vuex';
import { createLocalVue, mount } from '@vue/test-utils';
import ConfigProviderTorrent from '../../src/components/helpers/config-provider-torrent.vue';

const deferred = () => {
    let resolve;
    let reject;
    const promise = new Promise((done, fail) => {
        resolve = done;
        reject = fail;
    });
    return { promise, resolve, reject };
};

// Test for results waits for the 30s connect allowance, the read timeout and a 15s margin.
const budget = seconds => ((30 + seconds) * 1000) + 15000;

// Shape of GET providers/<id> (TorznabProvider.to_json) as used by the editor.
const torznabProvider = (timeout = 180) => ({
    id: 'indexer',
    name: 'Indexer',
    subType: 'torznab',
    config: {
        cookies: { enabled: false },
        search: {
            timeout,
            mode: 'eponly',
            fallback: false,
            daily: { enabled: true },
            manual: { enabled: true },
            backlog: { enabled: true },
            delay: { enabled: false, duration: 0 }
        }
    }
});

describe('ConfigProviderTorrent search timeout', () => {
    let localVue;
    let store;
    let provider;
    let get;
    let patch;
    let post;
    let wrapper;

    const flush = async () => {
        await new Promise(resolve => setTimeout(resolve));
        await localVue.nextTick();
    };

    const mountEditor = async () => {
        wrapper = mount(ConfigProviderTorrent, {
            localVue,
            store,
            propsData: { provider },
            mocks: { $snotify: { success: jest.fn(), error: jest.fn() } },
            stubs: ['app-link', 'config-template', 'config-textbox', 'config-toggle-slider', 'state-switch']
        });
        await flush();
    };

    const editTimeout = async seconds => {
        const input = wrapper.find('#indexer_search_timeout');
        input.setValue(String(seconds));
        await input.trigger('input');
    };

    const save = () => wrapper.find('button.config_submitter').trigger('click');

    const testBudget = async () => {
        post.mockClear();
        await wrapper.find('.test-provider button').trigger('click');
        await flush();
        expect(post).toHaveBeenCalledTimes(1);
        return post.mock.calls[0][2].timeout;
    };

    beforeEach(async () => {
        localVue = createLocalVue();
        localVue.use(Vuex);
        provider = torznabProvider();
        get = jest.fn().mockImplementation(() => Promise.resolve({ data: torznabProvider() }));
        patch = jest.fn();
        post = jest.fn().mockResolvedValue({ data: 'Indexer returned 1 results' });
        store = new Store({
            state: {
                auth: { client: { api: { get, patch, post } } },
                config: { layout: { themeName: 'dark' } }
            }
        });
        await mountEditor();
    });

    afterEach(() => {
        wrapper.destroy();
    });

    it('keeps the saved timeout for unsaved edits', async () => {
        await editTimeout(30);

        // The shallow edit copy shares config with the prop; the saved value must not follow it.
        expect(provider.config.search.timeout).toBe(30);
        expect(await testBudget()).toBe(budget(180));
    });

    it('reloads the saved timeout after switching away and back', async () => {
        await editTimeout(30);
        wrapper.destroy();

        // The unsaved edit is still in the shared provider config when the editor is mounted again.
        get.mockClear();
        await mountEditor();

        expect(provider.config.search.timeout).toBe(30);
        expect(await testBudget()).toBe(budget(180));
        expect(get).toHaveBeenCalledWith('providers/indexer');
    });

    it('uses a timeout only after the server accepted it', async () => {
        patch.mockRejectedValueOnce(new Error('Request failed with status code 500'));
        await editTimeout(60);
        await save();
        await flush();

        expect(patch).toHaveBeenCalledTimes(1);
        expect(patch.mock.calls[0][1].search.timeout).toBe(60);
        expect(await testBudget()).toBe(budget(180));

        // Retry succeeds; an edit made while the request is pending is not part of that save.
        const pending = deferred();
        patch.mockReturnValueOnce(pending.promise);
        await save();
        await editTimeout(90);
        pending.resolve({ data: {} });
        await flush();

        expect(patch).toHaveBeenCalledTimes(2);
        expect(await testBudget()).toBe(budget(60));

        await editTimeout(30);
        expect(await testBudget()).toBe(budget(60));
    });

    it('ignores a server read that is older than an accepted save', async () => {
        wrapper.destroy();
        const read = deferred();
        get.mockReturnValueOnce(read.promise);
        await mountEditor();

        await editTimeout(60);
        patch.mockResolvedValueOnce({ data: {} });
        await save();
        await flush();
        read.resolve({ data: torznabProvider(180) });
        await flush();

        expect(await testBudget()).toBe(budget(60));
    });

    it('waits for the upper bound while the saved timeout is unknown', async () => {
        // Unsaved edit to 30 while the server keeps 180, then switch away and back.
        await editTimeout(30);
        wrapper.destroy();
        const read = deferred();
        get.mockReturnValueOnce(read.promise);
        await mountEditor();

        expect(provider.config.search.timeout).toBe(30);
        expect(await testBudget()).toBe(budget(600));

        read.resolve({ data: torznabProvider(180) });
        await flush();
        expect(await testBudget()).toBe(budget(180));

        // A failed read leaves the timeout unknown.
        wrapper.destroy();
        get.mockRejectedValueOnce(new Error('Network Error'));
        await mountEditor();

        expect(await testBudget()).toBe(budget(600));
    });

    it('does not read a timeout for providers without one', async () => {
        wrapper.destroy();
        provider = torznabProvider();
        delete provider.config.search.timeout;
        get.mockClear();
        await mountEditor();

        expect(get).not.toHaveBeenCalled();
        expect(await testBudget()).toBe(budget(30));
    });
});
