<template>
    <main class="movie-library" :aria-busy="busy || loading ? 'true' : 'false'">
        <h1>{{ isAdd ? 'Add a movie' : movie ? movie.metadata.title : 'Movies' }}</h1>
        <nav aria-label="Movie navigation">
            <app-link href="movies/">Movie library</app-link>
            <span aria-hidden="true"> · </span>
            <app-link href="movies/add/">Add a movie</app-link>
        </nav>
        <p v-if="error" role="alert" class="alert alert-danger">{{ error }}</p>
        <p v-if="message" role="status" class="alert alert-success">{{ message }}</p>
        <p v-if="loading" role="status">Loading movies…</p>
        <button v-if="loadFailed" type="button" class="btn-medusa" @click="load">Retry loading</button>
        <template v-if="!loading && !loadFailed">
            <details class="movie-config">
                <summary>Movie metadata settings{{ config.configured ? ' (configured)' : ' (setup required)' }}</summary>
                <form @submit.prevent="saveToken">
                    <label for="movie-token">TMDB API Read Access Token</label>
                    <input id="movie-token" v-model="token" type="password" autocomplete="new-password" class="form-control" :disabled="busy" required>
                    <p>The saved token is never displayed. Enter a new token to replace it.</p>
                    <button type="submit" class="btn-medusa" :disabled="busy || !token">Save token</button>
                    <button v-if="config.configured" type="button" class="btn-medusa" :disabled="busy" @click="clearToken">Clear saved token</button>
                </form>
            </details>
            <template v-if="isAdd">
                <p v-if="!config.configured" role="status">Open Movie metadata settings and save your TMDB token to search.</p>
                <form @submit.prevent="search(1)">
                    <fieldset :disabled="busy || !config.configured">
                        <legend>Find a movie</legend>
                        <label for="movie-query">Title</label>
                        <input id="movie-query" v-model="query" type="search" class="form-control" required>
                        <label for="movie-year">Year (optional)</label>
                        <input id="movie-year" v-model="year" type="number" min="1" max="9999" class="form-control">
                        <button type="submit" class="btn-medusa">Search metadata</button>
                    </fieldset>
                </form>
                <p v-if="searched && candidates.length === 0" role="status">No matching movies. Try another title or year.</p>
                <ul v-if="candidates.length" class="movie-grid" aria-label="Movie search results">
                    <li v-for="candidate in candidates" :key="candidate.tmdbId">
                        <img v-if="candidate.posterUrl" :src="candidate.posterUrl" alt="" loading="lazy">
                        <h2>{{ candidate.title }} ({{ candidate.year || 'Year unknown' }})</h2>
                        <p>{{ candidate.overview }}</p>
                        <button type="button" class="btn-medusa" :disabled="busy" @click="select(candidate)">
                            Select {{ candidate.title }}
                        </button>
                    </li>
                </ul>
                <div v-if="searched" aria-label="Search pagination">
                    <button type="button" class="btn-medusa" :disabled="busy || searchPage <= 1" @click="search(searchPage - 1)">Previous results</button>
                    <span>Page {{ searchPage }}</span>
                    <button type="button" class="btn-medusa" :disabled="busy || candidates.length < 20 || searchPage >= 500" @click="search(searchPage + 1)">Next results</button>
                </div>
                <form v-if="selected" ref="addForm" tabindex="-1" @submit.prevent="addMovie">
                    <h2>Add {{ selected.title }} ({{ selected.year || 'Year unknown' }})</h2>
                    <movie-settings v-model="settings" :roots="config.roots" :qualities="config.qualities" :disabled="busy" />
                    <button type="submit" class="btn-medusa" :disabled="busy">Add to library</button>
                </form>
            </template>
            <template v-else-if="movie">
                <img v-if="movie.metadata.posterUrl" :src="movie.metadata.posterUrl" alt="" class="movie-poster">
                <p>{{ movie.metadata.year || 'Year unknown' }} · {{ movie.state }} · {{ movie.monitored ? 'Monitored' : 'Unmonitored' }}</p>
                <p>{{ movie.metadata.overview }}</p>
                <p v-if="movie.file">Managed file: {{ movie.file.path }} · {{ qualityName(movie.file.quality) }}</p>
                <p v-else>No managed movie file.</p>
                <h2>Release availability</h2>
                <ul v-if="movie.metadata.releases.length">
                    <li v-for="(release, index) in movie.metadata.releases" :key="index">
                        {{ release.country }} · {{ releaseKinds[release.kind] }} · {{ release.date }}
                    </li>
                </ul>
                <p v-else>Release availability unknown.</p>
                <ul v-if="movie.downloads.length" aria-label="Download state">
                    <li v-for="download in movie.downloads" :key="download.id">{{ download.releaseName }}: {{ download.status }}</li>
                </ul>
                <form @submit.prevent="saveMovie">
                    <movie-settings v-model="settings" :roots="config.roots" :qualities="config.qualities" :disabled="busy" />
                    <button type="submit" class="btn-medusa" :disabled="busy">Save preferences</button>
                    <button type="button" class="btn-medusa" :disabled="busy || !config.configured" @click="refreshMovie">Refresh metadata</button>
                </form>
                <p>Release searching, downloading, and importing are not available yet.</p>
                <button v-if="!removing" type="button" class="btn-medusa" :disabled="busy" @click="removing = true">Remove from library…</button>
                <div v-else role="group" aria-label="Confirm movie removal">
                    <p>Remove {{ movie.metadata.title }} from the library? Its files will stay on disk.</p>
                    <button type="button" class="btn-medusa" :disabled="busy" @click="removeMovie">Remove movie, keep files</button>
                    <button type="button" class="btn-medusa" :disabled="busy" @click="removing = false">Cancel</button>
                </div>
            </template>
            <template v-else>
                <p v-if="!movies.length" role="status">No movies on this page. Add a movie to get started.</p>
                <ul v-else class="movie-grid" aria-label="Movie library">
                    <li v-for="item in movies" :key="item.id">
                        <img v-if="item.metadata.posterUrl" :src="item.metadata.posterUrl" alt="" loading="lazy">
                        <h2><app-link :href="`movies/${item.id}/`">{{ item.metadata.title }} ({{ item.metadata.year || 'Year unknown' }})</app-link></h2>
                        <p>{{ item.state }} · {{ item.monitored ? 'Monitored' : 'Unmonitored' }}</p>
                        <p v-if="item.file">{{ qualityName(item.file.quality) }}</p>
                    </li>
                </ul>
                <div aria-label="Library pagination">
                    <button type="button" class="btn-medusa" :disabled="busy || page <= 1" @click="changePage(-1)">Previous page</button>
                    <span>Page {{ page }} · {{ total }} movies</span>
                    <button type="button" class="btn-medusa" :disabled="busy || page * 24 >= total" @click="changePage(1)">Next page</button>
                </div>
            </template>
        </template>
    </main>
</template>

<script>
import AppLink from './helpers/app-link.vue';
import MovieSettings from './movie-settings.vue';

const preferences = movie => ({
    monitored: movie ? movie.monitored : false,
    libraryRoot: movie ? movie.libraryRoot : '',
    quality: movie ? { ...movie.quality, allowed: [...movie.quality.allowed] } : { allowed: [512], cutoff: null }
});

export default {
    name: 'movies',
    components: { AppLink, MovieSettings },
    data() {
        return {
            movies: [], movie: null, candidates: [], selected: null,
            config: { configured: false, roots: [], qualities: [] },
            settings: preferences(), token: '', query: '', year: '',
            page: 1, total: 0, searchPage: 1, searched: false, removing: false,
            busy: false, loading: true, loadFailed: false, error: '', message: '', generation: 0,
            releaseKinds: { 1: 'Premiere', 2: 'Limited theatrical', 3: 'Theatrical', 4: 'Digital', 5: 'Physical', 6: 'TV' }
        };
    },
    computed: {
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
    max-width: 1100px;
    margin: 0 auto;
    padding: 1rem;
}

.movie-config { margin: 1.5rem 0; }

.movie-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: 1.5rem;
    list-style: none;
    padding: 0;
}

.movie-grid img,
.movie-poster {
    max-width: 140px;
    height: auto;
}

.movie-library form { margin: 1.5rem 0; }

.movie-library .form-control {
    max-width: 560px;
    margin-bottom: 1rem;
}

.movie-library button { margin: 0.5rem 0.5rem 0.5rem 0; }
</style>
