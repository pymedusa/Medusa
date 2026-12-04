import fs from 'fs';
import path from 'path';
import vm from 'vm';
import $ from 'jquery';

const vendor = fs.readFileSync(path.resolve(__dirname, '../../static/js/vender.js'), 'utf8');
// Exercise the shipped PNotify implementation, including its desktop fallback.
const pnotify = vendor.slice(vendor.indexOf('/*\nPNotify 2.1.0'), vendor.indexOf('// History'));
const notifications = fs.readFileSync(path.resolve(__dirname, '../../static/js/notifications.js'), 'utf8');

describe('Browser notifications', () => {
    let context;
    let notificationApi;
    let originalProperties;
    let originalAnimations;

    beforeEach(() => {
        jest.useFakeTimers();
        originalAnimations = $.fx.off;
        $.fx.off = true;
        originalProperties = {};
        for (const name of ['Notification', 'isSecureContext', 'displayNotification']) {
            originalProperties[name] = Object.getOwnPropertyDescriptor(window, name);
        }
        notificationApi = jest.fn(() => ({ close: jest.fn() }));
        notificationApi.permission = 'default';
        notificationApi.requestPermission = jest.fn().mockResolvedValue('default');
    });

    afterEach(() => {
        $('.ui-pnotify').remove();
        $(window).off('resize');
        $.fx.off = originalAnimations;
        for (const [name, descriptor] of Object.entries(originalProperties)) {
            if (descriptor) {
                Object.defineProperty(window, name, descriptor);
            } else {
                delete window[name];
            }
        }
        jest.clearAllTimers();
        jest.useRealTimers();
    });

    const load = (secure, api = notificationApi) => {
        Object.defineProperty(window, 'isSecureContext', { configurable: true, value: secure });
        Object.defineProperty(window, 'Notification', { configurable: true, value: api || undefined });
        context = vm.createContext({ window, document, navigator, jQuery: $, Notification: api || undefined, setTimeout, clearTimeout });
        vm.runInContext(pnotify, context);
        vm.runInContext(notifications, context);
    };

    const expectInPageNotification = () => {
        window.displayNotification('success', 'Saved', 'Settings saved', 'settings');
        const notice = context.PNotify.notices[0];
        expect(notice.options.auto_display).toBe(true); // eslint-disable-line camelcase
        expect(document.body.contains(notice.elem[0])).toBe(true);
        expect(notice.elem.css('display')).not.toBe('none');
        expect(notice.text_container.text()).toBe('Settings saved'); // eslint-disable-line camelcase
        expect(notificationApi).not.toHaveBeenCalled();
    };

    it.each([false, undefined])('shows in-page notifications without a secure context (%s)', secure => {
        load(secure);
        expect(notificationApi.requestPermission).not.toHaveBeenCalled();
        expectInPageNotification();
    });

    it('shows in-page notifications when the browser has no Notification API', () => {
        load(true, null);
        expect(notificationApi.requestPermission).not.toHaveBeenCalled();
        expectInPageNotification();
    });

    it('shows in-page notifications when permission is denied', () => {
        notificationApi.permission = 'denied';
        load(true);
        expect(notificationApi.requestPermission).not.toHaveBeenCalled();
        expectInPageNotification();
    });

    it('shows in-page notifications while permission is undecided', () => {
        load(true);
        expect(notificationApi.requestPermission).toHaveBeenCalledTimes(1);
        expectInPageNotification();
    });

    it('keeps desktop notifications when permission is already granted in a secure context', () => {
        notificationApi.permission = 'granted';
        load(true);
        window.displayNotification('success', 'Saved', 'Settings saved', 'settings');
        expect(notificationApi.requestPermission).not.toHaveBeenCalled();
        expect(notificationApi).toHaveBeenCalledWith('Saved', expect.objectContaining({ body: 'Settings saved', tag: 'settings' }));
    });

    it('keeps in-page notifications when requesting permission throws', () => {
        notificationApi.requestPermission.mockImplementation(() => {
            throw new Error('Permission request blocked');
        });
        expect(() => load(true)).not.toThrow();
        expectInPageNotification();
    });

    it('shows in-page notifications after a rejected request until permission is granted', async () => {
        notificationApi.requestPermission.mockRejectedValue(new Error('Permission request blocked'));
        load(true);
        await Promise.resolve();
        expect(notificationApi.requestPermission).toHaveBeenCalledTimes(1);
        expectInPageNotification();

        window.Notification.permission = 'granted';
        window.displayNotification('success', 'Saved', 'Settings saved', 'settings');
        expect(notificationApi).toHaveBeenCalledWith('Saved', expect.objectContaining({ tag: 'settings' }));
    });
});
