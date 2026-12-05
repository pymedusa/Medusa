<template>
    <main class="movie-library" :class="{ 'movie-light': isLight }" :aria-busy="busy || loading ? 'true' : 'false'">
        <header class="movie-page-header">
            <div v-if="movie" class="movie-breadcrumb">
                <app-link href="movies/"><span aria-hidden="true">←</span> Movie library</app-link>
            </div>
            <div v-else>
                <app-link v-if="isAdd" href="movies/" class="movie-back"><span aria-hidden="true">←</span> Movie library</app-link>
                <h1>{{ isAdd ? 'Add a movie' : 'Movies' }}</h1>
                <p v-if="!isAdd && !loading" class="movie-muted">{{ total }} {{ total === 1 ? 'movie' : 'movies' }} in your library</p>
            </div>
            <nav class="movie-actions" aria-label="Movie navigation">
                <button type="button" class="btn-medusa movie-button" :aria-expanded="showMetadataSettings ? 'true' : 'false'"
                        aria-controls="movie-metadata-settings" @click="showMetadataSettings = !showMetadataSettings">
                    <span class="glyphicon glyphicon-cog" aria-hidden="true" /> Metadata settings
                </button>
                <app-link v-if="!isAdd && !movie" href="movies/add/" class="btn-medusa movie-button movie-primary">
                    <span aria-hidden="true">+</span> Add a movie
                </app-link>
            </nav>
        </header>
        <p v-if="error" role="alert" class="alert alert-danger">{{ error }}</p>
        <p v-if="message" role="status" class="alert alert-success">{{ message }}</p>
        <p v-if="loading" role="status" class="movie-empty">Loading movies…</p>
        <button v-if="loadFailed" type="button" class="btn-medusa movie-button" @click="load">Retry loading</button>
        <template v-if="!loading && !loadFailed">
            <section v-if="showMetadataSettings" id="movie-metadata-settings" class="movie-panel movie-config" aria-labelledby="movie-config-heading">
                <h2 id="movie-config-heading">TMDB connection</h2>
                <p class="movie-muted">Connect TMDB to search for movies and refresh their metadata.</p>
                <form @submit.prevent="saveToken">
                    <label for="movie-token">API Read Access Token</label>
                    <div class="movie-token-row">
                        <input id="movie-token" v-model="token" type="password" autocomplete="new-password" class="form-control" :disabled="busy" required
                               :placeholder="config.configured ? 'Enter a replacement token' : 'Enter your TMDB token'">
                        <button type="submit" class="btn-medusa movie-button movie-primary" :disabled="busy || !token">Save token</button>
                        <button v-if="config.configured" type="button" class="btn-medusa movie-button" :disabled="busy" @click="clearToken">Clear saved token</button>
                    </div>
                    <p class="movie-help">{{ config.configured ? 'A token is saved. It is never shown here.' : 'Use the API Read Access Token from your TMDB account settings.' }}</p>
                </form>
            </section>
            <div v-if="!config.configured && !movie && !showMetadataSettings" class="movie-setup">
                <div><strong>Connect to TMDB</strong><p>Set up metadata search to find and add movies.</p></div>
                <button type="button" class="btn-medusa movie-button" @click="showMetadataSettings = true">Set up TMDB</button>
            </div>
            <template v-if="isAdd">
                <form class="movie-panel movie-search" @submit.prevent="search(1)">
                    <fieldset :disabled="busy || !config.configured">
                        <legend>Find a movie</legend>
                        <div class="movie-search-fields">
                            <div><label for="movie-query">Title</label><input id="movie-query" v-model="query" type="search" class="form-control" placeholder="Search by movie title" required></div>
                            <div><label for="movie-year">Year <span class="movie-muted">(optional)</span></label><input id="movie-year" v-model="year" type="number" min="1" max="9999" class="form-control" placeholder="Any year"></div>
                            <button type="submit" class="btn-medusa movie-button movie-primary">Search metadata</button>
                        </div>
                    </fieldset>
                </form>
                <p v-if="searched && candidates.length === 0" role="status" class="movie-empty">No matching movies. Try another title or year.</p>
                <ul v-if="candidates.length" class="movie-grid" aria-label="Movie search results">
                    <li v-for="candidate in candidates" :key="candidate.tmdbId" class="movie-card movie-search-card">
                        <movie-poster :src="candidate.posterUrl" />
                        <h2>{{ candidate.title }}</h2>
                        <p class="movie-muted">{{ candidate.year || 'Year unknown' }}</p>
                        <p class="movie-card-summary">{{ candidate.overview }}</p>
                        <button type="button" class="btn-medusa movie-button" :disabled="busy" @click="select(candidate)">Select {{ candidate.title }}</button>
                    </li>
                </ul>
                <div v-if="searched" class="movie-pagination" aria-label="Search pagination">
                    <button type="button" class="btn-medusa movie-button" :disabled="busy || searchPage <= 1" @click="search(searchPage - 1)">Previous results</button>
                    <span class="movie-muted">Page {{ searchPage }}</span>
                    <button type="button" class="btn-medusa movie-button" :disabled="busy || candidates.length < 20 || searchPage >= 500" @click="search(searchPage + 1)">Next results</button>
                </div>
                <form v-if="selected" ref="addForm" class="movie-panel movie-add-form" tabindex="-1" @submit.prevent="addMovie">
                    <h2>Add {{ selected.title }} <span class="movie-muted">({{ selected.year || 'Year unknown' }})</span></h2>
                    <movie-settings v-model="settings" :roots="config.roots" :qualities="config.qualities" :disabled="busy" />
                    <div class="movie-form-footer"><button type="submit" class="btn-medusa movie-button movie-primary" :disabled="busy || !settings.quality.allowed.length">Add to library</button></div>
                </form>
            </template>
            <template v-else-if="movie">
                <section class="movie-overview" aria-labelledby="movie-title">
                    <movie-poster :src="movie.metadata.posterUrl" />
                    <div class="movie-overview-copy">
                        <p class="movie-eyebrow">{{ movie.metadata.year || 'Year unknown' }} · Movie</p>
                        <h1 id="movie-title">{{ movie.metadata.title }}</h1>
                        <div class="movie-badges">
                            <span class="movie-badge" :class="{ 'movie-available': movie.file }">{{ movie.file ? 'Downloaded' : 'Missing' }}</span>
                            <span class="movie-muted">{{ movie.monitored ? 'Monitored' : 'Unmonitored' }}</span>
                        </div>
                        <p class="movie-synopsis">{{ movie.metadata.overview || 'No overview available.' }}</p>
                        <div class="movie-file-info">
                            <span class="movie-eyebrow">Library file</span>
                            <template v-if="movie.file"><p class="movie-file-path">{{ movie.file.path }}</p><span class="movie-muted">{{ qualityName(movie.file.quality) }}</span></template>
                            <p v-else class="movie-muted">No managed movie file yet.</p>
                        </div>
                        <button type="button" class="btn-medusa movie-button" :disabled="busy || !config.configured"
                                :title="config.configured ? 'Reload movie information from TMDB' : 'Connect TMDB in Metadata settings to refresh'" @click="refreshMovie">
                            <span class="glyphicon glyphicon-refresh" aria-hidden="true" /> Refresh metadata
                        </button>
                    </div>
                </section>
                <div class="movie-details-grid">
                    <form class="movie-panel movie-preferences" @submit.prevent="saveMovie">
                        <h2>Library preferences</h2>
                        <movie-settings v-model="settings" :roots="config.roots" :qualities="config.qualities" :disabled="busy" />
                        <div class="movie-form-footer"><button type="submit" class="btn-medusa movie-button movie-primary" :disabled="busy || !settings.quality.allowed.length">Save preferences</button></div>
                    </form>
                    <aside class="movie-side-panels">
                        <section class="movie-panel" aria-labelledby="movie-releases-heading">
                            <h2 id="movie-releases-heading">Release dates</h2>
                            <ul v-if="movie.metadata.releases.length" class="movie-releases">
                                <li v-for="(release, index) in movie.metadata.releases" :key="index">
                                    <span><strong>{{ releaseKinds[release.kind] }}</strong><small class="movie-muted">{{ release.country }}</small></span>
                                    <time :datetime="release.date">{{ release.date }}</time>
                                </li>
                            </ul>
                            <p v-else class="movie-muted">No release dates available.</p>
                        </section>
                        <section v-if="movie.downloads.length" class="movie-panel" aria-label="Download state">
                            <h2>Downloads</h2>
                            <p v-for="download in movie.downloads" :key="download.id">{{ download.releaseName }} <span class="movie-muted">{{ download.status }}</span></p>
                        </section>
                        <div class="movie-remove">
                            <button v-if="!removing" type="button" class="movie-remove-button" :disabled="busy" @click="removing = true">Remove from library…</button>
                            <div v-else class="movie-panel" role="group" aria-label="Confirm movie removal">
                                <p>Remove {{ movie.metadata.title }} from the library? Its files will stay on disk.</p>
                                <div class="movie-actions">
                                    <button type="button" class="btn-medusa movie-button movie-danger" :disabled="busy" @click="removeMovie">Remove movie, keep files</button>
                                    <button type="button" class="btn-medusa movie-button" :disabled="busy" @click="removing = false">Cancel</button>
                                </div>
                            </div>
                        </div>
                    </aside>
                </div>
                <p class="movie-footnote">Movie downloads and importing are not available yet.</p>
            </template>
            <template v-else>
                <div v-if="!movies.length" role="status" class="movie-empty">
                    <span class="glyphicon glyphicon-film" aria-hidden="true" />
                    <h2>{{ page === 1 ? 'Your movie library is empty' : 'No movies on this page' }}</h2>
                    <p class="movie-muted">Find a movie to add it to your library.</p>
                    <app-link href="movies/add/" class="btn-medusa movie-button movie-primary">Add a movie</app-link>
                </div>
                <ul v-else class="movie-grid" aria-label="Movie library">
                    <li v-for="item in movies" :key="item.id" class="movie-card">
                        <app-link :href="`movies/${item.id}/`" class="movie-card-link">
                            <movie-poster :src="item.metadata.posterUrl" />
                            <h2>{{ item.metadata.title }}</h2>
                            <p class="movie-muted">{{ item.metadata.year || 'Year unknown' }}</p>
                        </app-link>
                        <div class="movie-card-status">
                            <span class="movie-badge" :class="{ 'movie-available': item.file }">{{ item.file ? 'Downloaded' : 'Missing' }}</span>
                            <span class="movie-muted">{{ item.monitored ? 'Monitored' : 'Unmonitored' }}</span>
                        </div>
                        <p v-if="item.file" class="movie-help">{{ qualityName(item.file.quality) }}</p>
                    </li>
                </ul>
                <div v-if="total > 24 || page > 1" class="movie-pagination" aria-label="Library pagination">
                    <button type="button" class="btn-medusa movie-button" :disabled="busy || page <= 1" @click="changePage(-1)">Previous page</button>
                    <span class="movie-muted">Page {{ page }} of {{ Math.max(1, Math.ceil(total / 24)) }}</span>
                    <button type="button" class="btn-medusa movie-button" :disabled="busy || page * 24 >= total" @click="changePage(1)">Next page</button>
                </div>
            </template>
        </template>
    </main>
</template>

<script>
import AppLink from './helpers/app-link.vue';
import MovieSettings from './movie-settings.vue';
import MoviePoster from './movie-poster.vue';

const preferences = movie => ({
    monitored: movie ? movie.monitored : false,
    libraryRoot: movie ? movie.libraryRoot : '',
    quality: movie ? { ...movie.quality, allowed: [...movie.quality.allowed] } : { allowed: [512], cutoff: null }
});

export default {
    name: 'movies',
    components: { AppLink, MovieSettings, MoviePoster },
    data() {
        return {
            movies: [], movie: null, candidates: [], selected: null,
            config: { configured: false, roots: [], qualities: [] },
            settings: preferences(), token: '', query: '', year: '', showMetadataSettings: false,
            page: 1, total: 0, searchPage: 1, searched: false, removing: false,
            busy: false, loading: true, loadFailed: false, error: '', message: '', generation: 0,
            releaseKinds: { 1: 'Premiere', 2: 'Limited theatrical', 3: 'Theatrical', 4: 'Digital', 5: 'Physical', 6: 'TV' }
        };
    },
    computed: {
        isLight() {
            const { config } = this.$store.state;
            return Boolean(config && config.layout && config.layout.themeName === 'light');
        },
        api() {
            return this.$store.state.auth.client.api;
        },
        isAdd() {
            return this.$route.name === 'addMovie';
        }
    },
    watch: {
        '$route.fullPath': 'load'
    },
    mounted() {
        this.load();
    },
    beforeDestroy() {
        this.generation++;
        this.token = '';
    },
    methods: {
        errorMessage(error) {
            return (error.response && error.response.data && error.response.data.error) || 'Could not reach Medusa. Check the connection and try again.';
        },
        async load() {
            const generation = ++this.generation;
            this.loading = true;
            this.loadFailed = false;
            this.busy = false;
            this.error = '';
            this.message = '';
            this.movie = null;
            this.selected = null;
            this.removing = false;
            this.token = '';
            try {
                const id = this.$route.params.movieId;
                const [config, result] = await Promise.all([
                    this.api.get('movies/config'),
                    this.isAdd ? Promise.resolve(null) : this.api.get(id ? `movies/${id}` : 'movies', { params: { page: this.page, limit: 24 } })
                ]);
                if (generation !== this.generation) {
                    return;
                }
                this.config = config.data;
                if (id) {
                    this.movie = result.data;
                    this.settings = preferences(this.movie);
                } else if (result) {
                    this.movies = result.data.results;
                    this.total = result.data.total;
                }
            } catch (error) {
                if (generation === this.generation) {
                    this.error = this.errorMessage(error);
                    this.loadFailed = true;
                }
            } finally {
                if (generation === this.generation) {
                    this.loading = false;
                }
            }
        },
        async perform(request, complete) {
            if (this.busy) {
                return;
            }
            const { generation } = this;
            this.busy = true;
            this.error = '';
            this.message = '';
            try {
                const result = await request();
                if (generation === this.generation) {
                    complete(result.data);
                }
            } catch (error) {
                if (generation === this.generation) {
                    this.error = this.errorMessage(error);
                }
            } finally {
                if (generation === this.generation) {
                    this.busy = false;
                }
            }
        },
        saveToken() {
            const { token } = this;
            this.token = '';
            return this.perform(() => this.api.patch('movies/config', { accessToken: token }), data => {
                this.config.configured = data.configured;
                this.message = 'Movie metadata token saved.';
            });
        },
        clearToken() {
            this.token = '';
            return this.saveToken();
        },
        search(page) {
            this.selected = null;
            this.candidates = [];
            this.searched = false;
            return this.perform(() => this.api.get('movies/search', { params: { title: this.query, year: this.year || undefined, page } }), data => {
                this.candidates = data;
                this.searchPage = page;
                this.searched = true;
            });
        },
        select(candidate) {
            this.selected = candidate;
            this.$nextTick(() => this.$refs.addForm.focus());
        },
        addMovie() {
            return this.perform(() => this.api.post('movies', { tmdbId: this.selected.tmdbId, settings: this.settings }), data => {
                this.$router.push({ name: 'movie', params: { movieId: data.id } });
            });
        },
        saveMovie() {
            return this.perform(() => this.api.patch(`movies/${this.movie.id}`, this.settings), data => {
                this.movie = data;
                this.settings = preferences(data);
                this.message = 'Movie preferences saved.';
            });
        },
        refreshMovie() {
            return this.perform(() => this.api.post(`movies/${this.movie.id}`, { action: 'refresh' }), data => {
                this.movie = data;
                this.message = 'Movie metadata refreshed. Unsaved preferences have been kept in the form.';
            });
        },
        removeMovie() {
            return this.perform(() => this.api.delete(`movies/${this.movie.id}`), () => this.$router.push({ name: 'movies' }));
        },
        changePage(direction) {
            this.page += direction;
            return this.load();
        },
        qualityName(id) {
            const quality = this.config.qualities.find(item => item.id === id);
            return quality ? quality.name : 'Unknown quality';
        }
    }
};
</script>

<style scoped>
.movie-library {
    --movie-surface: #2b2b2b;
    --movie-input: #202020;
    --movie-border: #464646;
    --movie-muted: #b8b8b8;
    --movie-text: #eee;

    max-width: 1200px;
    margin: 0 auto;
    padding: 20px 0 32px;
    color: var(--movie-text);
}

.movie-library.movie-light {
    --movie-surface: #fff;
    --movie-input: #fafafa;
    --movie-border: #d5d8da;
    --movie-muted: #616970;
    --movie-text: #272c30;
}

.movie-library h1 {
    margin: 0;
    font-size: 30px;
    font-weight: 600;
    line-height: 1.25;
}

.movie-library h2 {
    margin: 0 0 20px;
    font-size: 18px;
    font-weight: 600;
    line-height: 1.4;
}

.movie-muted {
    color: var(--movie-muted);
}

.movie-help {
    margin: 10px 0 0;
    color: var(--movie-muted);
    font-size: 12px;
    line-height: 1.5;
}

.movie-page-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 20px;
    margin-bottom: 28px;
}

.movie-page-header p {
    margin: 8px 0 0;
}

.movie-back {
    display: inline-block;
    margin-bottom: 12px;
}

.movie-actions {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
}

.movie-library .movie-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    min-height: 38px;
    padding: 8px 14px;
    border: 1px solid var(--movie-border);
    border-radius: 5px;
    color: var(--movie-text);
    background: var(--movie-surface);
    box-shadow: none;
    text-shadow: none;
    font-size: 13px;
    font-weight: 600;
    line-height: 1.4;
    text-decoration: none;
    white-space: normal;
}

.movie-library .movie-button:hover {
    border-color: #6b9d81;
    background: var(--movie-input);
}

.movie-library .movie-button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
}

.movie-library .movie-primary {
    color: #fff;
    background: #26734f;
    border-color: #398961;
}

.movie-library .movie-primary:hover {
    color: #fff;
    background: #205f42;
}

.movie-library .movie-danger {
    color: #fff;
    background: #98413f;
    border-color: #98413f;
}

.movie-library button:focus-visible,
.movie-library a:focus-visible,
.movie-library input:focus-visible,
.movie-library summary:focus-visible {
    outline: 2px solid #68ad88;
    outline-offset: 3px;
}

.movie-library .form-control {
    height: 40px;
    border: 1px solid var(--movie-border);
    border-radius: 4px;
    color: var(--movie-text);
    background: var(--movie-input);
    box-shadow: none;
}

.movie-library label {
    margin-bottom: 8px;
    font-weight: 600;
    font-size: 13px;
}

.movie-panel {
    min-width: 0;
    padding: 24px;
    border: 1px solid var(--movie-border);
    border-radius: 7px;
    background: var(--movie-surface);
}

.movie-config {
    margin-bottom: 24px;
}

.movie-config > p {
    margin: -10px 0 20px;
}

.movie-token-row {
    display: flex;
    gap: 10px;
    align-items: center;
    flex-wrap: wrap;
}

.movie-token-row input {
    flex: 1 1 240px;
    min-width: 0;
}

.movie-setup {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 20px;
    margin-bottom: 28px;
    padding: 16px 20px;
    border: 1px solid var(--movie-border);
    border-left: 3px solid #43966a;
    border-radius: 5px;
    background: var(--movie-surface);
}

.movie-setup p {
    margin: 4px 0 0;
    color: var(--movie-muted);
    font-size: 13px;
}

.movie-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(175px, 1fr));
    gap: 28px 22px;
    padding: 0;
    margin: 0;
    list-style: none;
}

.movie-card {
    min-width: 0;
}

.movie-card-link {
    display: block;
    color: inherit;
}

.movie-card-link:hover {
    color: inherit;
    text-decoration: none;
}

.movie-card-link:hover .movie-artwork {
    box-shadow: 0 0 0 2px #68ad88;
}

.movie-card h2 {
    margin: 14px 0 4px;
    font-size: 15px;
    overflow-wrap: anywhere;
}

.movie-card p {
    margin: 0 0 10px;
    font-size: 13px;
}

.movie-card-status {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    font-size: 12px;
}

.movie-badge {
    display: inline-block;
    padding: 3px 8px;
    border-radius: 4px;
    border: 1px solid var(--movie-border);
    font-size: 11px;
    font-weight: 600;
}

.movie-available {
    color: #7dd3a3;
    border-color: #467b5d;
}

.movie-light .movie-available {
    color: #24643f;
}

.movie-badges {
    display: flex;
    gap: 12px;
    align-items: center;
    margin: 14px 0 20px;
    font-size: 13px;
}

.movie-pagination {
    display: flex;
    justify-content: center;
    align-items: center;
    gap: 20px;
    margin-top: 32px;
    padding-top: 20px;
    border-top: 1px solid var(--movie-border);
    font-size: 13px;
}

.movie-empty {
    padding: 48px 20px;
    border: 1px dashed var(--movie-border);
    border-radius: 7px;
    text-align: center;
}

.movie-empty > .glyphicon {
    margin-bottom: 20px;
    font-size: 36px;
    color: var(--movie-muted);
}

.movie-empty h2 {
    margin-bottom: 8px;
}

.movie-empty p {
    margin-bottom: 24px;
}

.movie-overview {
    display: grid;
    grid-template-columns: 180px minmax(0, 1fr);
    gap: 32px;
    margin: 8px 0 32px;
}

.movie-overview-copy {
    padding: 4px 0;
}

.movie-eyebrow {
    margin: 0 0 10px;
    color: var(--movie-muted);
    font-size: 12px;
    font-weight: 600;
}

.movie-synopsis {
    max-width: 760px;
    margin: 0 0 22px;
    line-height: 1.7;
}

.movie-file-info {
    margin-bottom: 20px;
}

.movie-file-info p {
    margin: 6px 0 0;
    font-size: 13px;
}

.movie-file-path {
    overflow-wrap: anywhere;
}

.movie-details-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.7fr) minmax(260px, 1fr);
    align-items: start;
    gap: 24px;
}

.movie-side-panels {
    display: grid;
    gap: 20px;
    min-width: 0;
}

.movie-releases {
    list-style: none;
    margin: 0;
    padding: 0;
}

.movie-releases li {
    display: flex;
    justify-content: space-between;
    align-items: start;
    gap: 12px;
    padding: 12px 0;
    border-bottom: 1px solid var(--movie-border);
    font-size: 12px;
}

.movie-releases li:first-child {
    padding-top: 0;
}

.movie-releases li:last-child {
    border-bottom: 0;
    padding-bottom: 0;
}

.movie-releases small {
    display: block;
    margin-top: 4px;
    font-size: 11px;
}

.movie-releases time {
    white-space: nowrap;
}

.movie-form-footer {
    display: flex;
    justify-content: flex-end;
    margin-top: 22px;
    padding-top: 20px;
    border-top: 1px solid var(--movie-border);
}

.movie-remove {
    padding: 0 2px;
}

.movie-remove-button {
    padding: 6px 0;
    border: 0;
    color: var(--movie-muted);
    background: none;
    font-size: 12px;
    text-decoration: underline;
}

.movie-footnote {
    margin: 20px 0 0;
    color: var(--movie-muted);
    font-size: 12px;
}

.movie-search {
    margin-bottom: 28px;
}

.movie-search fieldset {
    min-width: 0;
}

.movie-search legend {
    margin: 0 0 18px;
    border: 0;
    color: var(--movie-text);
    font-size: 17px;
    font-weight: 600;
}

.movie-search-fields {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 140px auto;
    align-items: end;
    gap: 16px;
}

.movie-search-card {
    display: flex;
    flex-direction: column;
}

.movie-card .movie-card-summary {
    display: -webkit-box;
    -webkit-line-clamp: 3;
    -webkit-box-orient: vertical;
    overflow: hidden;
    line-height: 1.6;
}

.movie-search-card .movie-button {
    margin-top: auto;
}

.movie-add-form {
    margin-top: 28px;
}

@media (max-width: 800px) {
    .movie-details-grid {
        grid-template-columns: minmax(0, 1fr);
    }

    .movie-side-panels {
        grid-template-columns: minmax(0, 1fr);
    }

    .movie-search-fields {
        grid-template-columns: minmax(0, 1fr) 120px;
    }

    .movie-search-fields > button {
        grid-column: 1 / -1;
        justify-self: start;
    }
}

@media (max-width: 540px) {
    .movie-library {
        padding-top: 12px;
    }

    .movie-library h1 {
        font-size: 25px;
    }

    .movie-page-header {
        flex-direction: column;
        align-items: stretch;
        gap: 16px;
        margin-bottom: 22px;
    }

    .movie-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 24px 14px;
    }

    .movie-card h2 {
        font-size: 14px;
    }

    .movie-card-status {
        gap: 5px;
        font-size: 11px;
    }

    .movie-overview {
        grid-template-columns: 100px minmax(0, 1fr);
        gap: 18px;
    }

    .movie-overview-copy {
        display: contents;
    }

    .movie-overview > .movie-artwork {
        grid-column: 1;
        grid-row: 1 / 4;
    }

    .movie-overview-copy > .movie-eyebrow {
        grid-column: 2;
        margin: 0;
        align-self: end;
    }

    .movie-overview-copy > h1 {
        grid-column: 2;
    }

    .movie-badges {
        grid-column: 2;
        flex-wrap: wrap;
        margin: 0;
        gap: 8px;
        align-self: start;
    }

    .movie-synopsis {
        grid-column: 1 / -1;
        margin: 0;
    }

    .movie-file-info {
        grid-column: 1 / -1;
        margin: 0;
    }

    .movie-overview-copy > button {
        grid-column: 1 / -1;
        justify-self: start;
    }

    .movie-panel {
        padding: 18px;
    }

    .movie-setup {
        align-items: flex-start;
        gap: 12px;
        padding: 16px;
    }

    .movie-setup button {
        flex-shrink: 0;
    }

    .movie-search-fields {
        grid-template-columns: minmax(0, 1fr);
    }

    .movie-token-row {
        flex-direction: column;
        align-items: stretch;
    }

    .movie-token-row input {
        flex: auto;
    }

    .movie-pagination {
        gap: 10px;
    }
}
</style>
