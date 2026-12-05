<template>
    <div id="provider-options-torrent">
        <!-- Newznab section -->
        <div v-if="Object.keys(editProvider).length > 0" class="providerDiv" :id="`${editProvider.id}Div`">
            <config-textbox v-if="'customUrl' in editProvider.config" v-model="editProvider.config.customUrl" label="Custom Url" :id="`${editProvider.id}_custom_url`">
                <p>The URL should include the protocol (and port if applicable).  Examples:  http://192.168.1.4/ or http://localhost:3000/</p>
            </config-textbox>

            <config-textbox v-if="'apikey' in editProvider.config && editProvider.config.subType !== 'torznab'" v-model="editProvider.config.apikey" type="password" label="API key" :id="`${editProvider.id}_api_key`" />

            <config-textbox v-if="'digest' in editProvider.config" v-model="editProvider.config.digest" type="password" label="Digest" :id="`${editProvider.id}_digest`" />

            <config-textbox v-if="'hash' in editProvider.config" v-model="editProvider.config.hash" label="Hash" :id="`${editProvider.id}_hash`" />

            <config-textbox v-if="'username' in editProvider.config" v-model="editProvider.config.username" label="Username" :id="`${editProvider.id}_username`" />

            <config-textbox v-if="'password' in editProvider.config" v-model="editProvider.config.password" autocomplete="no" type="password" label="Password" :id="`${editProvider.id}_password`" />

            <config-textbox v-if="editProvider.config.cookies.enabled || editProvider.subType === 'torrentrss'"
                            v-model="editProvider.config.cookies.values" label="Cookies" :id="`${editProvider.id}_cookies`">
                <template v-if="editProvider.config.cookies.required">
                    <p>eg. {{editProvider.config.cookies.required.map(cookie => cookie + '=xx;').join('').slice(0, -1)}}</p>
                    <p>This provider requires the following cookies: {{editProvider.config.cookies.required.join(', ')}}.
                        <br>For a step by step guide please follow the link to our <app-link href="https://github.com/pymedusa/Medusa/wiki/Configure-Providers-with-captcha-protection">WIKI</app-link>
                    </p>
                </template>
            </config-textbox>

            <config-textbox v-if="'passkey' in editProvider.config" v-model="editProvider.config.passkey" label="Passkey" :id="`${editProvider.id}_passkey`" />

            <config-textbox v-if="'pin' in editProvider.config" v-model="editProvider.config.pin" type="password" label="Pin" :id="`${editProvider.id}_pin`" />

            <config-textbox v-if="'pid' in editProvider.config" v-model="editProvider.config.pid" type="password" label="Pid" :id="`${editProvider.id}_pid`" />

            <config-textbox-number v-if="'ratio' in editProvider.config" v-model="editProvider.config.ratio" :min="-1" :step="0.1" label="Seed ratio" :id="`${editProvider.id}_seed_ratio`">
                <p>Configure a desired seeding ratio. Used by the (automated download handler in config - postprocessing)
                    <br>-1 for provider specific option is disabled.
                    <br>0 for not using a seed ratio. Actions configured in the download handler, will not wait for finished seeding.
                    <br>If disabled the global option is used in config - postprocessing (automated download handling))
                </p>
            </config-textbox-number>

            <config-textbox-number
                v-if="'minseed' in editProvider.config"
                v-model="editProvider.config.minseed" label="Minimum seeders" :min="0" :step="1"
                :id="`${editProvider.id}_min_seed`"
            />

            <config-textbox-number
                v-if="'minleech' in editProvider.config"
                v-model="editProvider.config.minleech" label="Minimum leechers" :min="0" :step="1"
                :id="`${editProvider.id}_min_leech`"
            />

            <config-textbox-number
                v-if="'timeout' in editProvider.config.search"
                v-model="editProvider.config.search.timeout"
                label="Search read timeout (seconds)"
                :min="30"
                :max="600"
                :step="1"
                :id="`${editProvider.id}_search_timeout`"
            >
                <p>HTTP read timeout for Torznab search requests. Default 30; range 30–600. Use a higher value for slow indexers (for example aMuTorrent / ED2K).</p>
            </config-textbox-number>

            <config-toggle-slider v-if="'confirmed' in editProvider.config" v-model="editProvider.config.confirmed" label="Confirmed downloads" :name="`${editProvider.id}_confirmed`" :id="`${editProvider.id}_confirmed`">
                <p>only download torrents from trusted or verified uploaders ?</p>
            </config-toggle-slider>

            <config-toggle-slider v-if="'ranked' in editProvider.config" v-model="editProvider.config.ranked" label="Ranked torrents" :name="`${editProvider.id}_ranked`" :id="`${editProvider.id}_ranked`">
                <p>only download ranked torrents (trusted releases)</p>
            </config-toggle-slider>

            <config-template v-if="'sorting' in editProvider.config" label-for="sorting" label="Sorting results by">
                <select id="sorting" class="form-control input-sm max-input350" v-model="editProvider.config.sorting">
                    <option value="last">last</option>
                    <option value="seeders">seeders</option>
                    <option value="leechers">leechers</option>
                </select>
            </config-template>

            <config-toggle-slider v-if="'freeleech' in editProvider.config" v-model="editProvider.config.freeleech" label="Freeleech" :name="`${editProvider.id}_freeleech`" :id="`${editProvider.id}_freeleech`">
                <p>only download <b>"FreeLeech"</b> torrents.</p>
            </config-toggle-slider>

            <config-toggle-slider v-model="editProvider.config.search.daily.enabled" label="Enable daily searches" :name="`${editProvider.id}_enable_daily`" :id="`${editProvider.id}_enable_daily`">
                <p>enable provider to perform daily searches.</p>
            </config-toggle-slider>

            <config-toggle-slider v-model="editProvider.config.search.manual.enabled" label="Enable manual searches" :name="`${editProvider.id}_enable_manual`" :id="`${editProvider.id}_enable_manual`">
                <p>enable provider to be used in 'Manual Search' feature.</p>
            </config-toggle-slider>

            <config-toggle-slider v-model="editProvider.config.search.backlog.enabled" label="Enable backlog searches" :name="`${editProvider.id}_enable_backlog`" :id="`${editProvider.id}_enable_backlog`">
                <p>enable provider to perform backlog searches.</p>
            </config-toggle-slider>

            <config-template label-for="backlog_search_mode" label="Backlog search mode">
                <div class="radio-item">
                    <input type="radio" :name="`${editProvider.id}_search_mode_sponly`" :id="`${editProvider.id}_search_mode_sponly`" value="sponly" v-model="editProvider.config.search.mode">
                    <label for="one">Season packs only</label>
                </div>
                <div class="radio-item">
                    <input type="radio" :name="`${editProvider.id}_search_mode_eponly`" :id="`${editProvider.id}_search_mode_eponly`" value="eponly" v-model="editProvider.config.search.mode">
                    <label for="one">Episodes only</label>
                </div>
                <p>when searching with backlog you can choose to have it look for season packs only, or choose to have it build a complete season from just single episodes.</p>
            </config-template>

            <config-toggle-slider v-model="editProvider.config.search.fallback" label="Enable fallback" :name="`${editProvider.id}_enable_fallback`" :id="`${editProvider.id}_enable_fallback`">
                <p>when searching for a complete season depending on search mode you may return no results, this helps by restarting the search using the opposite search mode.</p>
            </config-toggle-slider>

            <config-toggle-slider v-model="editProvider.config.search.delay.enabled" label="Enable search delay" :name="`${editProvider.id}_enable_search_delay`" :id="`${editProvider.id}_enable_search_delay`">
                <p>Enable to delay downloads for this provider for an x amount of hours. The provider will start snatching results for a specific episode after a delay has expired, compared to when it first got a result for the specific episode.</p>
                <p>A negative value will have the daily search accepts results before the episode scheduled air date/time.</p>
                <p>Proper and Backlog searches are exempted from the delay.</p>
            </config-toggle-slider>

            <config-textbox-number
                v-if="editProvider.config.search.delay.enabled" :value="editProvider.config.search.delay.duration / 60.0"
                label="Search delay (hours)" :id="`${editProvider.id}_search_delay_duration`" :step="0.5"
                @input="editProvider.config.search.delay.duration = $event * 60"
            >
                <p>Amount of hours to wait for downloading a result compared to the first result for a specific episode.</p>
            </config-textbox-number>
        </div>
        <button class="btn-medusa config_submitter" :disabled="saving" @click="save" style="float: left">Save Changes</button>
        <!-- Use the last saved timeout: Test for results only sends providerId and the server
             still searches with the persisted setting until Save Changes is used. -->
        <test-provider
            v-if="Object.keys(editProvider).length > 0"
            :provider-id="editProvider.id"
            :provider-name="editProvider.name"
            :search-timeout="testSearchTimeout"
        />
    </div>
</template>

<script>
import { mapState } from 'vuex';
import {
    AppLink,
    ConfigTextbox,
    ConfigTextboxNumber,
    ConfigTemplate,
    ConfigToggleSlider
} from '.';
import TestProvider from './test-provider.vue';

const DEFAULT_SEARCH_TIMEOUT = 30;
// Upper bound of the server-side search timeout (TorznabProvider MAX_SEARCH_TIMEOUT).
const MAX_SEARCH_TIMEOUT = 600;

/**
 * Check whether a provider config has a Torznab search read timeout.
 * @param {object} config - Provider config.
 * @returns {boolean} - True when the config has a search timeout.
 */
const hasSearchTimeout = config => {
    const search = config && config.search;
    return Boolean(search) && Object.prototype.hasOwnProperty.call(search, 'timeout');
};

/**
 * Read the Torznab search read timeout from a provider config.
 * @param {object} config - Provider config.
 * @returns {number} - Timeout in seconds, or the default when the provider has none.
 */
const searchTimeoutOf = config => (hasSearchTimeout(config) ? config.search.timeout : DEFAULT_SEARCH_TIMEOUT);

export default {
    name: 'config-provider-torrent',
    components: {
        AppLink,
        ConfigTextbox,
        ConfigTextboxNumber,
        ConfigTemplate,
        ConfigToggleSlider,
        TestProvider
    },
    props: {
        provider: {
            type: Object,
            required: true
        }
    },
    data() {
        return {
            saving: false,
            editProvider: {},
            // The shallow editProvider copy shares config with the provider prop, so form edits
            // also change provider.config. Keep the persisted timeout as an independent value;
            // null while it is not known from the server.
            savedSearchTimeout: DEFAULT_SEARCH_TIMEOUT,
            // Incremented by each accepted save, so an older server read cannot overwrite it.
            savedSearchTimeoutVersion: 0
        };
    },
    computed: {
        ...mapState({
            client: state => state.auth.client
        }),
        testSearchTimeout() {
            // Until the server confirms the saved timeout, wait for the largest one it accepts,
            // so the client never gives up before the server.
            const { savedSearchTimeout } = this;
            return savedSearchTimeout === null ? MAX_SEARCH_TIMEOUT : savedSearchTimeout;
        }
    },
    mounted() {
        const { provider } = this;
        this.editProvider = { ...provider };
        if (hasSearchTimeout(provider.config)) {
            // The shared config can hold an unsaved edit after a provider switch.
            this.savedSearchTimeout = null;
            this.loadSavedSearchTimeout();
        }
    },
    methods: {
        async loadSavedSearchTimeout() {
            const { editProvider, savedSearchTimeoutVersion } = this;
            try {
                const { data } = await this.client.api.get(`providers/${editProvider.id}`);
                if (savedSearchTimeoutVersion === this.savedSearchTimeoutVersion && hasSearchTimeout(data && data.config)) {
                    this.savedSearchTimeout = data.config.search.timeout;
                }
            } catch (error) {
                // Keep the timeout unknown: the test then waits for the upper bound.
            }
        },
        async save() {
            const { editProvider } = this;
            // Read before the request: edits made while it is pending are not part of this save.
            const sentSearchTimeout = searchTimeoutOf(editProvider.config);
            // Disable the save button until we're done.
            this.saving = true;

            try {
                await this.client.api.patch(`providers/${editProvider.id}`, editProvider.config);
                // The server accepted this value; test-provider applies the same 30-600 bounds.
                this.savedSearchTimeoutVersion += 1;
                this.savedSearchTimeout = sentSearchTimeout;
                this.$snotify.success(
                    `Saved provider ${editProvider.name}`,
                    'Saved',
                    { timeout: 5000 }
                );
            } catch (error) {
                this.$snotify.error(
                    `Error while trying to save provider ${editProvider.name}`,
                    'Error'
                );
            } finally {
                this.saving = false;
            }
        }
    }
};
</script>

<style>
</style>
