import Vuex from 'vuex';
import { createLocalVue, shallowMount } from '@vue/test-utils';
import ConfigNotifications from '../../src/components/config-notifications.vue';
import fixtures from '../__fixtures__/common.json';

describe('Jellyfin connection settings', () => {
    const mount = post => {
        const localVue = createLocalVue();
        localVue.use(Vuex);
        const state = JSON.parse(JSON.stringify(fixtures.state));
        state.config.notifiers.jellyfin = { enabled: true, host: 'https://media/jellyfin', apiKey: 'unsaved-key' };
        return shallowMount({ ...ConfigNotifications, beforeMount: [] }, {
            localVue,
            stubs: ['vue-snotify'],
            store: new Vuex.Store({ state }),
            computed: { client: () => ({ api: { post } }) }
        });
    };

    it('tests current settings, disables the button, and displays the server result as text', async () => {
        let finish;
        const post = jest.fn(() => new Promise(resolve => {
            finish = resolve;
        }));
        const wrapper = mount(post);
        expect(wrapper.findAll('#testJellyfin')).toHaveLength(1);
        const button = wrapper.find('#testJellyfin');
        await button.trigger('click');
        expect(button.element.disabled).toBe(true);
        expect(post).toHaveBeenCalledWith('notifications/jellyfin/test', { host: 'https://media/jellyfin', apiKey: 'unsaved-key' });
        finish({ data: { success: true, message: 'Connected to Jellyfin <12.4>.' } });
        await wrapper.vm.$nextTick();
        await wrapper.vm.$nextTick();
        expect(wrapper.find('#testJellyfin-result').text()).toBe('Connected to Jellyfin <12.4>.');
        expect(wrapper.find('#testJellyfin-result').element.children.length).toBe(0);
        expect(button.element.disabled).toBe(false);
        expect(wrapper.find('#jellyfin_apikey').attributes('type')).toBe('password');
        expect(post).toHaveBeenCalledTimes(1);
        wrapper.destroy();
    });

    it('shows authentication failure and permits another attempt after a transport failure', async () => {
        const post = jest.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({
            data: { success: false, message: 'Jellyfin rejected authentication; check the API key.' }
        });
        const wrapper = mount(post);
        await wrapper.vm.testJellyfin();
        expect(wrapper.vm.jellyfinTesting).toBe(false);
        expect(wrapper.vm.jellyfinTestInfo).toContain('try again');
        await wrapper.vm.testJellyfin();
        expect(wrapper.vm.jellyfinTestInfo).toContain('rejected authentication');
        expect(wrapper.vm.jellyfinTesting).toBe(false);
        wrapper.destroy();
    });
});
