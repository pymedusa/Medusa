import axios from 'axios';
import Restart from '../../src/components/restart.vue';

// Exercise the component with real Axios URL resolution and simulated server responses.
describe('Restart after changing the web root', () => {
    let context;
    let requests;
    let pid;
    let available;
    let location;

    beforeEach(() => {
        jest.useFakeTimers();
        requests = [];
        pid = 100;
        available = true;
        location = window.location;
        delete window.location;
        window.location = { href: 'http://localhost:8081/restart/' };
    });

    afterEach(() => {
        jest.clearAllTimers();
        jest.useRealTimers();
        window.location = location;
    });

    const setup = (oldRoot, newRoot) => {
        const documentBase = `http://localhost:8081${oldRoot}/`;
        let href = `${documentBase}restart/`;
        window.location = {
            get href() {
                return href;
            },
            set href(value) {
                href = new URL(value, documentBase).href;
            }
        };
        const adapter = config => {
            requests.push({ method: config.method, url: axios.getUri(config), data: config.data });
            if (!available) {
                return Promise.reject(new Error('Server is restarting'));
            }
            return Promise.resolve({ data: { pid }, status: 200, headers: {}, config });
        };
        context = {
            ...Restart.data(),
            general: { webRoot: newRoot, defaultPage: 'schedule' },
            systemPid: 100,
            shutdown: false,
            client: {
                api: axios.create({ baseURL: `${oldRoot}/api/v2/`, adapter }),
                apiRoute: axios.create({ baseURL: `${oldRoot}/`, adapter })
            }
        };
    };

    const poll = async () => {
        jest.advanceTimersByTime(1000);
        // Flush the Axios request and the component's response handlers.
        await new Promise(jest.requireActual('timers').setImmediate);
    };

    it.each([
        ['', '/medusa', '/medusa/'],
        ['/medusa', '/tv', '/tv/'],
        ['/medusa', '', '/'],
        ['/medusa', '/', '/'],
        ['/medusa', '/medusa', '/medusa/'],
        ['', '', '/'],
        ['', 'medusa/', '/medusa/'],
        ['/old', '/apps/medusa/', '/apps/medusa/']
    ])('restarts from "%s" into "%s"', async (oldRoot, newRoot, base) => {
        setup(oldRoot, newRoot);

        Restart.methods.restart.call(context);
        await poll();

        expect(requests[0]).toEqual({
            method: 'post', url: `${oldRoot}/api/v2/system/operation`,
            data: JSON.stringify({ type: 'RESTART', pid: 100 })
        });
        expect(requests[1].url).toBe(`${base}home/is_alive/`);
        expect(context.status).toBe('shutting_down');
        expect(context.client.api.defaults.baseURL).toBe(`${oldRoot}/api/v2/`);
        expect(context.client.apiRoute.defaults.baseURL).toBe(`${oldRoot}/`);

        available = false;
        await poll();
        expect(context.status).toBe('initializing');

        available = true;
        pid = '';
        await poll();
        expect(context.status).toBe('initializing');

        pid = 200;
        await poll();
        expect(context.status).toBe('restarted');
        const count = requests.length;
        jest.advanceTimersByTime(5000);
        expect(window.location.href).toBe(`http://localhost:8081${base}schedule/`);
        expect(requests).toHaveLength(count);
    });

    it('keeps shutdown on the current root without polling or navigating', async () => {
        setup('/old', '/new');
        context.shutdown = true;
        context.shutdownMedusa = Restart.methods.shutdownMedusa.bind(context);

        Restart.methods.restart.call(context);
        await poll();

        expect(requests).toEqual([{
            method: 'post', url: '/old/api/v2/system/operation',
            data: JSON.stringify({ type: 'SHUTDOWN', pid: 100 })
        }]);
        expect(context.startShutdown).toBe(true);
        expect(window.location.href).toBe('http://localhost:8081/old/restart/');
    });
});
