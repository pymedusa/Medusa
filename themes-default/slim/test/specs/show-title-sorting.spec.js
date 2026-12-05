import Poster from '../../src/components/show-list/poster.vue';
import { showlistTableMixin } from '../../src/mixins/show-list';

const layouts = [
    {
        name: 'table',
        comparator: context => showlistTableMixin.methods.sortTitle.bind(context)
    },
    {
        name: 'poster',
        comparator: context => {
            const sortKey = Poster.data.call(context).option.getSortData.name;
            return (x, y) => {
                const keyX = sortKey({ title: x });
                const keyY = sortKey({ title: y });
                return keyX < keyY ? -1 : (keyX > keyY ? 1 : 0);
            };
        }
    }
];

layouts.forEach(({ name, comparator }) => {
    describe(`${name} show title sorting`, () => {
        const titles = ['Zoo', 'black-ish', 'Breaking Bad', 'the Americans', 'An Idiot Abroad', 'A to Z'];

        it('sorts lowercase titles alphabetically when including articles (#8987)', () => {
            const compare = comparator({ stateLayout: { sortArticle: true } });
            expect([...titles].sort(compare)).toEqual([
                'A to Z', 'An Idiot Abroad', 'black-ish', 'Breaking Bad', 'the Americans', 'Zoo'
            ]);
        });

        it('ignores articles while preserving the title A to Z', () => {
            const compare = comparator({ stateLayout: { sortArticle: false } });
            expect([...titles].sort(compare)).toEqual([
                'A to Z', 'the Americans', 'black-ish', 'Breaking Bad', 'An Idiot Abroad', 'Zoo'
            ]);
        });

        it.each([true, false])('treats differently cased titles equally with sortArticle=%s', sortArticle => {
            const compare = comparator({ stateLayout: { sortArticle } });
            expect(compare('black-ish', 'BLACK-ISH')).toBe(0);
        });
    });
});
