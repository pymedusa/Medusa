import fs from 'fs';
import os from 'os';
import path from 'path';
import gulp from 'gulp';

// Isolate the stream's byte handling from optional native optimizers.
jest.mock('gulp-imagemin', () => () => {
    const { Transform } = require('stream');
    return new Transform({
        objectMode: true,
        transform(file, encoding, callback) {
            callback(null, file);
        }
    });
});
jest.mock('imagemin-pngquant', () => jest.fn());

describe('Theme image sync', () => {
    let destination;
    let src;

    afterEach(() => {
        src.mockRestore();
        fs.rmSync(destination, { recursive: true, force: true });
    });

    it('preserves binary GIF, PNG and JPEG contents through the image pipeline', async () => {
        destination = fs.mkdtempSync(path.join(os.tmpdir(), 'medusa-image-sync-'));
        const source = path.resolve(__dirname, '../../static/images');
        const filenames = ['loading.gif', 'imdb16.png', 'poster-dark.jpg'];
        const readImages = gulp.src.bind(gulp);
        src = jest.spyOn(gulp, 'src').mockImplementation((glob, options) => readImages(
            filenames.map(filename => path.join(source, filename)),
            { ...options, base: source }
        ));
        jest.doMock('../../package.json', () => ({
            config: { cssThemes: [{ name: 'test', dest: destination }] }
        }));
        const { sync } = require('../../gulpfile');

        await new Promise((resolve, reject) => {
            sync(error => error ? reject(error) : resolve());
        });

        for (const filename of filenames) {
            expect(fs.readFileSync(path.join(destination, 'assets/img', filename)))
                .toEqual(fs.readFileSync(path.join(source, filename)));
        }
    });
});
