import Vuex, { Store } from 'vuex';
import VueRouter from 'vue-router';
import { createLocalVue, shallowMount } from '@vue/test-utils';
import { ConfigGeneral } from '../../src/components';
import consts from '../../src/store/modules/config/consts';
import fixtures from '../__fixtures__/common';

describe('ConfigGeneral.test.js', () => {
    let localVue;
    let store;

    beforeEach(() => {
        localVue = createLocalVue();
        localVue.use(Vuex);
        localVue.use(VueRouter);

        const { state } = fixtures;
        store = new Store({
            modules: {
                consts: {
                    getters: consts.getters,
                    state: state.config.consts
                },
                config: {
                    state: state.config
                }
            }
        });
    });

    it('offers both package channels without GitHub credentials and keeps Git branch filtering', () => {
        const options = ConfigGeneral.computed.githubRemoteBranchesOptions;
        const general = { git: {} };
        expect(options.call({ general, system: { releaseChannel: 'stable' }, gitRemoteBranches: ['stable', 'nightly'] })).toEqual([
            { text: 'Stable', value: 'stable' },
            { text: 'Nightly', value: 'nightly' }
        ]);
        expect(options.call({ general, system: {}, gitRemoteBranches: ['master', 'develop', 'feature'] })).toEqual([
            { text: 'master', value: 'master' }
        ]);
    });

    it('renders', () => {
        // Prevents `TypeError: $(...).tabs is not a function`
        ConfigGeneral.beforeMount = () => {};

        const wrapper = shallowMount(ConfigGeneral, {
            localVue,
            store,
            stubs: [
                'app-link',
                'file-browser',
                'name-pattern',
                'select-list',
                'toggle-button'
            ],
            computed: {
                timePresetOptions() {
                    return [
                        { value: '%I:%M:%S %p', text: '03:32:16 PM' },
                        { value: '%H:%M:%S', text: '15:32:16' }
                    ];
                },
                datePresetOptions() {
                    return [
                        { value: '%x', text: 'Use System Default' },
                        { value: '%Y-%m-%d', text: '2019-11-21' },
                        { value: '%a, %Y-%m-%d', text: 'Thu, 2019-11-21' },
                        { value: '%A, %Y-%m-%d', text: 'Thursday, 2019-11-21' },
                        { value: '%y-%m-%d', text: '19-11-21' },
                        { value: '%a, %y-%m-%d', text: 'Thu, 19-11-21' },
                        { value: '%A, %y-%m-%d', text: 'Thursday, 19-11-21' },
                        { value: '%m/%d/%Y', text: '11/21/2019' },
                        { value: '%a, %m/%d/%Y', text: 'Thu, 11/21/2019' }
                    ];
                }
            }
        });

        expect(wrapper.element).toMatchSnapshot();
    });
});

describe('Channel preview', () => {
    it('prevents overlapping previews and discards a result after the selection changes', async () => {
        const get = jest.fn().mockResolvedValue({ data: { status: 'success', message: 'equal' } });
        const state = { selectedBranch: 'nightly', client: { apiRoute: { get } }, checkoutBranch: jest.fn() };
        state.compareDBUpgrade = ConfigGeneral.methods.compareDBUpgrade.bind(state);
        const first = state.compareDBUpgrade();
        ConfigGeneral.methods.validateCheckoutBranch.call(state);
        state.selectedBranch = 'stable';
        await first;
        expect(get).toHaveBeenCalledTimes(1);
        expect(state.checkoutBranch).not.toHaveBeenCalled();
        expect(state.pendingCheckout).toBeNull();
    });

    it.each(['upgrade', 'equal'])('sends the verified preview for %s and handles stale releases', async message => {
        const preview = { channel: 'nightly', tag: 'v1.0.0-nightly.20261201', commit: 'a'.repeat(40), sha256: 'b'.repeat(64) };
        const get = jest.fn().mockResolvedValue({ data: { status: 'success', message, preview } });
        const post = jest.fn().mockRejectedValue(new Error('Release changed'));
        const state = {
            selectedBranch: 'nightly',
            client: { apiRoute: { get }, api: { post } },
            $modal: { show: jest.fn() },
            $snotify: { error: jest.fn() }
        };
        state.checkoutBranch = ConfigGeneral.methods.checkoutBranch.bind(state);
        await ConfigGeneral.methods.compareDBUpgrade.call(state);
        expect(post).toHaveBeenCalledTimes(message === 'upgrade' ? 0 : 1);
        expect(state.$modal.show.mock.calls).toEqual(message === 'upgrade' ? [['query-upgrade-database', { selectedBranch: 'nightly' }]] : []);
        if (message === 'upgrade') {
            await state.checkoutBranch();
        }
        expect(post).toHaveBeenCalledWith('system/operation', { type: 'CHECKOUT_BRANCH', branch: 'nightly', preview }, { timeout: 1200000 });
        expect(state.$modal.show).not.toHaveBeenCalledWith('query-restart');
        expect(state.$snotify.error).toHaveBeenCalled();
        expect(state.checkoutBranchMessage).toBe('');
    });
});
