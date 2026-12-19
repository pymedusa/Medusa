import Vue from 'vue';
import Vuex from 'vuex';
import VueRouter from 'vue-router';
import { createLocalVue, shallowMount } from '@vue/test-utils';
import { AppHeader } from '../../src/components';
import fixtures from '../__fixtures__/common';

describe('AppHeader.test.js', () => {
    let localVue;
    let $store;
    let routerBase;

    beforeEach(() => {
        localVue = createLocalVue();
        localVue.use(Vuex);
        localVue.use(VueRouter);
        const { state } = fixtures;

        $store = {
            state
        };

        routerBase = '/'; // This might be '/webroot'
    });

    it('renders', () => {
        const router = new VueRouter({
            base: routerBase,
            routes: [{
                path: '/home/displayShow',
                name: 'show',
                query: {
                    showslug: 'tvdb253463'
                },
                meta: {
                    topMenu: 'home'
                }
            }]
        });

        const wrapper = shallowMount(AppHeader, {
            localVue,
            router,
            mocks: {
                $store
            }
        });

        // We need to puth the query params on the route. Therefor we push a new route.
        // The query params cannot be pulled from the routes: [{..}]. It has to be passed.
        const route = {
            path: '/home/displayShow',
            name: 'show',
            query: {
                showslug: 'tvdb253463'
            }
        };

        wrapper.vm.$router.push(route);

        Vue.nextTick(() => {
            expect(wrapper.element).toMatchSnapshot();
        });
    });
});

describe('Checking for updates', () => {
    it.each([
        [{ response: { status: 400, data: { error: 'Version already up to date' } } }, true],
        [{ response: { status: 503 } }, false],
        [new Error('Offline'), false]
    ])('distinguishes a confirmed current version from failed requests', async (error, current) => {
        const post = jest.fn().mockRejectedValue(error);
        const $snotify = { info: jest.fn(), error: jest.fn() };
        const confirmDialog = jest.fn();
        await AppHeader.methods.checkForupdates.call({ client: { api: { post } }, $snotify, confirmDialog });
        expect($snotify.info).toHaveBeenCalledTimes(current ? 2 : 1);
        expect($snotify.error).toHaveBeenCalledTimes(current ? 0 : 1);
        expect(confirmDialog).not.toHaveBeenCalled();
    });
});

it('shows the local branch warning without prompting for an update', async () => {
    const warning = 'Local branch is ahead of the remote. No update is available.';
    const post = jest.fn().mockRejectedValue({ response: { status: 409, data: { error: warning } } });
    const $snotify = { info: jest.fn(), error: jest.fn() };
    const confirmDialog = jest.fn();
    const state = { client: { api: { post } }, $snotify, confirmDialog };
    await AppHeader.methods.checkForupdates.call(state);
    expect($snotify.info).toHaveBeenLastCalledWith(warning);
    expect($snotify.error).not.toHaveBeenCalled();
    expect(confirmDialog).not.toHaveBeenCalled();
    post.mockResolvedValueOnce({});
    await AppHeader.methods.checkForupdates.call(state, 'click');
    expect(confirmDialog).toHaveBeenCalledWith('click', 'newversion');
});
