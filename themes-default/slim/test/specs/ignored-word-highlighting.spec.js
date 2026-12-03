import path from 'path';
import { compile } from 'sass';
import Vuex, { Store } from 'vuex';
import VueRouter from 'vue-router';
import { createLocalVue, mount } from '@vue/test-utils';
import SnatchSelection from '../../src/components/snatch-selection.vue';
import general from '../../src/store/modules/config/general';

describe('Ignored words in manual search results (#4781)', () => {
    let wrapper;
    let stylesheet;
    const originalResizeObserver = global.ResizeObserver;

    beforeAll(() => {
        global.ResizeObserver = class {
            observe() {}

            unobserve() {}

            disconnect() {}
        };
        // Jest mocks stylesheet imports, so load the real table colors explicitly.
        stylesheet = document.createElement('style');
        stylesheet.textContent = compile(path.join(__dirname, '../../src/style/vgt-table.scss')).css;
        document.head.append(stylesheet);
    });

    afterAll(() => {
        stylesheet.remove();
        global.ResizeObserver = originalResizeObserver;
    });

    afterEach(() => {
        if (wrapper) {
            wrapper.destroy();
        }
    });

    it.each([
        ['global ignored words', { ignored: ['DL.DD+.2.0'], highlighted: true }],
        ['show ignored words', { ignoredWords: ['DL.DD+.2.0'], highlighted: true }],
        ['show exclusions', { ignored: ['DL.DD+.2.0'], ignoredWords: ['dl.dd+.2.0'], ignoredWordsExclude: true }],
        ['no ignored words', {}]
    ])('renders literal, case-insensitive highlighting for %s', async (_, options) => {
        const { ignored = [], ignoredWords = [], ignoredWordsExclude = false, highlighted = false } = options;
        const localVue = createLocalVue();
        localVue.use(Vuex);
        localVue.use(VueRouter);
        const router = new VueRouter();
        await router.push({ query: { season: '1', episode: '1' } });
        const show = {
            id: { slug: 'tvdb123' },
            title: 'Example',
            config: { anime: false, release: {
                ignoredWords, ignoredWordsExclude, requiredWords: [], requiredWordsExclude: false
            } }
        };
        const releases = [
            'Example.S01E01.DL.DD+.2.0.H264',
            'Example.S01E01.dl.dd+.2.0.H264',
            'Example.S01E01.DL.DDD.2.0.H264',
            'Example.S01E01.DLxDD+x2x0.H264'
        ];
        const cache = releases.map((release, index) => ({
            identifier: String(index), release, showSlug: show.id.slug, season: 1, episodes: [1],
            provider: { name: 'Example provider', imageName: 'missing.png' },
            quality: 0, size: 1024, seeders: 1, leechers: 0
        }));
        const store = new Store({
            state: {
                config: { general: {}, layout: {}, search: { filters: { ignored, required: [], undesired: [] } } },
                provider: { providers: [{ config: { enabled: true }, cache }] },
                history: { episodeHistory: {} }, queue: { queueitems: [] }
            },
            getters: {
                getCurrentShow: () => show,
                effectiveIgnored: general.getters.effectiveIgnored,
                effectiveRequired: general.getters.effectiveRequired,
                fuzzyParseDateTime: () => value => value
            },
            mutations: {
                currentShow: jest.fn(), claimProviderCache: jest.fn(), releaseProviderCache: jest.fn()
            },
            actions: {
                getProviders: jest.fn(),
                getProviderCacheResults: jest.fn().mockResolvedValue({ providersSearched: 1, totalSearchResults: cache })
            }
        });
        wrapper = mount(SnatchSelection, {
            localVue, store, router, attachTo: document.body,
            propsData: { slug: show.id.slug },
            mocks: {
                $cookies: { get: () => null, set: jest.fn() }
            },
            stubs: { ShowHeader: true, ShowHistory: true, Backstretch: true, 'vue-snotify': true }
        });
        await localVue.nextTick();

        const cells = wrapper.findAll('tbody td.release');
        expect(cells).toHaveLength(releases.length);
        releases.forEach((release, index) => {
            const cell = cells.wrappers.find(candidate => candidate.text() === release);
            expect(cell).toBeDefined();
            const text = cell.find('span').element;
            expect(window.getComputedStyle(text).color === 'red').toBe(highlighted && index < 2);
        });
    });
});
