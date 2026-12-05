// Run with yarn test:layout after yarn playwright install chromium.
// jsdom cannot measure wrapping, so exercise the real templates and CSS in Chromium.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
const sass = require('sass');

const root = path.resolve(__dirname, '../..');
const component = fs.readFileSync(path.join(root, 'src/components/display-show.vue'), 'utf8');
const containers = component.match(/<div class="subtitles align-center">[\s\S]*?<\/div>\s*<\/div>/g);
assert.equal(containers.length, 2, 'Test both episode-table templates');
const styles = [
    fs.readFileSync(path.join(root, 'static/css/style.css'), 'utf8'),
    sass.compile(path.join(root, 'src/style/vgt-table.scss')).css,
    component.split('<style scoped>')[1].split('</style>')[0].replace(/>>>/g, ' ')
].join('\n');

(async () => {
    const browser = await chromium.launch({ headless: true });
    try {
        const page = await browser.newPage();
        for (const width of [480, 1024]) {
            await page.setViewportSize({ width, height: 800 });
            for (const template of containers) {
                for (const count of [0, 1, 40]) {
                    await page.setContent(`<style>${styles}</style><div id="fixture"></div>`);
                    await page.addScriptTag({ path: path.join(root, 'node_modules/vue/dist/vue.js') });
                    await page.evaluate(({ template, count }) => {
                        new window.Vue({
                            el: '#fixture',
                            data: { props: { row: { subtitles: Array.from({ length: count }, (_, i) => i === 0 ? 'und' : `lang-${i}`) } } },
                            methods: { searchSubtitle() {} },
                            template: `<div class="displayShow vgt-table-styling"><table class="vgt-table"><thead><tr><th>Title</th><th>Subtitles</th><th>Status</th><th>Search</th></tr></thead><tbody><tr><td>Episode title</td><td>${template}</td><td>Downloaded</td><td>Search</td></tr></tbody></table></div>`
                        });
                    }, { template, count });
                    const result = await page.evaluate(() => {
                        const flags = [...document.querySelectorAll('.subtitles img')].map(img => img.getBoundingClientRect());
                        const table = document.querySelector('table').getBoundingClientRect();
                        const cell = document.querySelector('.subtitles').parentElement.getBoundingClientRect();
                        return {
                            count: flags.length,
                            rows: new Set(flags.map(rect => rect.top)).size,
                            fits: table.right <= innerWidth,
                            contained: flags.every(rect => rect.left >= cell.left && rect.right <= cell.right && rect.bottom <= cell.bottom),
                            intact: flags.every(rect => rect.width === 16 && rect.height === 11)
                        };
                    });
                    assert.equal(result.count, count);
                    assert.ok(result.fits, `Table overflows at width=${width}, flags=${count}`);
                    assert.ok(result.contained, 'Flags stay inside their cell');
                    assert.ok(result.intact, 'Flags retain their original dimensions');
                    if (count === 40) {
                        assert.ok(result.rows > 1, 'Forty flags wrap onto multiple rows');
                    }
                }
            }
        }
        console.log('Subtitle layout: both templates passed at 480px and 1024px with 0, 1 and 40 flags.');
    } finally {
        await browser.close();
    }
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
