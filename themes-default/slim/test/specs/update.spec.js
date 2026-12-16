import Update from '../../src/components/update.vue';

describe('Manual updates', () => {
    it('requests one coordinated update after checking availability', async () => {
        const post = jest.fn().mockResolvedValue({});
        const state = { ...Update.data(), client: { api: { post } } };
        await Update.methods.performUpdate.call(state);

        expect(post.mock.calls.map(call => call[1])).toEqual([{ type: 'NEED_UPDATE' }, { type: 'UPDATE' }]);
        expect(state.updateStatus).toBe('yes');
    });

    it.each([
        [{ response: { status: 400, data: { error: 'Update not needed' } } }, 'Update not needed.'],
        [new Error('Timeout'), 'Unable to check for updates. Please try again.']
    ])('stops and explains why an update cannot proceed', async (error, message) => {
        const post = jest.fn().mockRejectedValue(error);
        const state = { ...Update.data(), client: { api: { post } } };
        await Update.methods.performUpdate.call(state);

        expect(post).toHaveBeenCalledTimes(1);
        expect(state.needUpdateStatus).toBe('no');
        expect(state.checkMessage).toBe(message);
    });
});
