import Update from '../../src/components/update.vue';

describe('Manual updates', () => {
    it('requests one coordinated update after checking availability', async () => {
        const post = jest.fn().mockResolvedValue({});
        const state = { ...Update.data(), client: { api: { post } } };
        await Update.methods.performUpdate.call(state);

        expect(post.mock.calls.map(call => call[1])).toEqual([{ type: 'NEED_UPDATE' }, { type: 'UPDATE' }]);
        expect(state.updateStatus).toBe('yes');
    });

    it('stops when no update is available', async () => {
        const post = jest.fn().mockRejectedValue(new Error('No update'));
        const state = { ...Update.data(), client: { api: { post } } };
        await Update.methods.performUpdate.call(state);

        expect(post).toHaveBeenCalledTimes(1);
        expect(state.needUpdateStatus).toBe('no');
    });
});
