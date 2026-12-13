import ConfigSearch from '../../src/components/config-search.vue';

describe('torrent connection test directory', () => {
    beforeEach(() => {
        global.MEDUSA = { config: { layout: { loading: 'Loading' } } };
    });
    afterEach(() => {
        delete global.MEDUSA;
    });
    it.each(['/volume1/new-downloads', ''])('sends the unsaved directory %s', async path => {
        const get = jest.fn().mockResolvedValue({ data: 'Success' });
        const vm = {
            clients: { torrents: { method: 'downloadstation', host: 'http://nas.test', username: 'user', password: 'pass', path } },
            clientsConfig: { torrent: { downloadstation: { testStatus: '' } } },
            client: { apiRoute: { get } }
        };
        await ConfigSearch.methods.testTorrentClient.call(vm);
        expect(get).toHaveBeenCalledWith('home/testTorrent', { params: {
            torrent_method: 'downloadstation', // eslint-disable-line camelcase
            torrent_path: path, // eslint-disable-line camelcase
            host: 'http://nas.test', username: 'user', password: 'pass'
        } });
        expect(vm.clientsConfig.torrent.downloadstation.testStatus).toBe('Success');
    });
});
