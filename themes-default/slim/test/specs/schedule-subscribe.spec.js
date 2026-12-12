import Vuex, { Store } from 'vuex';
import { createLocalVue, mount } from '@vue/test-utils';
import Schedule from '../../src/components/schedule.vue';

describe('Schedule calendar subscription', () => {
    let originalBase;
    let wrapper;

    beforeEach(() => {
        originalBase = document.querySelector('base').getAttribute('href');
    });

    afterEach(() => {
        if (wrapper) {
            wrapper.destroy();
        }
        document.querySelector('base').setAttribute('href', originalBase);
    });

    it.each([
        ['http://localhost:8081/', 'webcal://localhost:8081/calendar'],
        ['http://mysite.com/', 'webcal://mysite.com/calendar'],
        ['https://mysite.com/medusa/', 'webcal://mysite.com/medusa/calendar'],
        ['http://mysite.com/medusa/', 'webcal://mysite.com/medusa/calendar'],
        ['https://mysite.com:8443/medusa/', 'webcal://mysite.com:8443/medusa/calendar'],
        ['https://mysite.com/apps/medusa/', 'webcal://mysite.com/apps/medusa/calendar'],
        ['http://[::1]:8081/medusa/', 'webcal://[::1]:8081/medusa/calendar']
    ])('resolves the subscription against application base %s', (base, expected) => {
        document.querySelector('base').setAttribute('href', base);
        const localVue = createLocalVue();
        localVue.use(Vuex);
        const store = new Store({
            state: {
                config: {
                    general: {},
                    layout: { schedule: 'list', comingEps: {} }
                },
                schedule: { categories: [], displayCategory: {} }
            },
            getters: { indexerIdToName: () => () => undefined },
            actions: { getSchedule: jest.fn() }
        });
        wrapper = mount(Schedule, {
            localVue,
            store,
            stubs: ['List', 'Banner', 'Poster', 'Calendar', 'Backstretch', 'ToggleButton']
        });

        const link = wrapper.find('.subscribe a');
        expect(link.attributes('href')).toBe(expected);
        expect(link.attributes('target')).toBe('_self');
    });
});
