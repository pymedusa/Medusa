import ConfigNotifications from '../../src/components/config-notifications.vue';
import brrr from '../../src/store/modules/config/notifiers/brrr';

describe('brrr notification settings', () => {
    it.each([true, false])('tests unsaved settings and shows delivery status %s', async success => {
        const post = jest.fn().mockResolvedValue({ data: { success } });
        const vm = {
            client: { api: { post } },
            notifiers: { brrr: { ...brrr.state, key: 'br_dev_unsaved' } },
            brrrTesting: false
        };
        await ConfigNotifications.methods.testBrrr.call(vm);
        expect(post).toHaveBeenCalledWith('internal/testBrrr', { key: 'br_dev_unsaved' });
        expect(vm.brrrTestInfo).toContain(success ? 'Notification sent' : 'Unable to send');
        expect(vm.brrrTesting).toBe(false);
    });

    it('restores the test button after a failed request', async () => {
        const vm = {
            client: { api: { post: jest.fn().mockRejectedValue(new Error('Failed')) } },
            notifiers: { brrr: { key: 'br_usr_test' } }
        };
        await ConfigNotifications.methods.testBrrr.call(vm);
        expect(vm.brrrTesting).toBe(false);
        expect(vm.brrrTestInfo).toContain('Unable to test');
    });
});
