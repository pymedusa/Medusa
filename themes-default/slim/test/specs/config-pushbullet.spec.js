import ConfigNotifications from '../../src/components/config-notifications.vue';

describe('Pushbullet test notification', () => {
    it.each(['medusa-news', ''])('sends the selected channel %s and device', async channel => {
        const apiRoute = jest.fn().mockResolvedValue({ data: 'Success' });
        const context = {
            notifiers: { pushbullet: { api: 'test-token', device: 'test-device', channel } },
            client: { apiRoute },
            pushbulletTestInfo: ''
        };
        await ConfigNotifications.methods.testPushbulletApi.call(context);
        expect(apiRoute).toHaveBeenCalledWith('home/testPushbullet', {
            params: { api: 'test-token', device: 'test-device', channel }
        });
        expect(context.pushbulletTestInfo).toBe('Success');
    });
});
