<template>
    <div class="test-provider">
        <button class="btn-medusa config_submitter" @click="test">Test for results</button>
        <state-switch v-if="loading" state="loading" :theme="layout.themeName" />
        <span v-else v-show="testResult" class="testresult">{{testResult}}</span>
    </div>
</template>
<script>
import { mapState } from 'vuex';
import StateSwitch from './state-switch.vue';

// Shared Axios stays at 30s for ordinary API calls. Provider tests must wait for
// the server's connect allowance plus the configured read timeout, with a
// bounded transport margin so a slow success or a 504 from the API still reaches
// the editor.
const DEFAULT_SEARCH_TIMEOUT_SECONDS = 30;
const SEARCH_CONNECT_TIMEOUT_SECONDS = 30;
const TRANSPORT_MARGIN_MS = 15000;
const MAX_SEARCH_TIMEOUT_SECONDS = 600;

export default {
    name: 'test-provider',
    components: {
        StateSwitch
    },
    props: {
        providerId: String,
        providerName: String,
        // Torznab search read timeout in seconds; omitted for providers without one.
        searchTimeout: {
            type: Number,
            default: DEFAULT_SEARCH_TIMEOUT_SECONDS
        }
    },
    data() {
        return {
            testResult: '',
            loading: false
        };
    },
    computed: {
        ...mapState({
            layout: state => state.config.layout,
            client: state => state.auth.client
        }),
        clientTimeoutMs() {
            const seconds = Number(this.searchTimeout);
            const bounded = Number.isFinite(seconds) ?
                Math.min(Math.max(seconds, DEFAULT_SEARCH_TIMEOUT_SECONDS), MAX_SEARCH_TIMEOUT_SECONDS) :
                DEFAULT_SEARCH_TIMEOUT_SECONDS;
            return ((SEARCH_CONNECT_TIMEOUT_SECONDS + bounded) * 1000) + TRANSPORT_MARGIN_MS;
        }
    },
    methods: {
        async test() {
            const { providerId, providerName, clientTimeoutMs } = this;
            this.testResult = '';
            this.loading = true;
            try {
                const response = await this.client.api.post(
                    'providers/internal/operation',
                    { type: 'TESTPROVIDER', providerId },
                    { timeout: clientTimeoutMs }
                )
                    .catch(error => {
                        const status = error && error.response && error.response.status;
                        const data = error && error.response && error.response.data;
                        if ([404, 401, 504].includes(status)) {
                            const message = (data && data.error) || (typeof data === 'string' ? data : null);
                            throw new Error(message || `Provider test failed with HTTP ${status}`);
                        }
                        if (!error.response) {
                            // Network / Axios timeout: error.response is absent.
                            throw new Error(error.message || 'Network error while testing provider');
                        }
                        throw error;
                    });
                this.testResult = response.data;
            } catch (error) {
                this.testResult = error && error.message ? error.message : String(error);
                this.$snotify.error(
                    `Error while trying to test provider ${providerName} for results`,
                    'Error'
                );
            } finally {
                this.loading = false;
            }
        }
    }
};
</script>
<style scoped>
.test-provider {
    float: left;
}

.test-provider > button {
    margin: 0 5px;
}

.testresult {
    border-style: solid;
    border-width: 1px;
    padding: 1px 4px 4px 4px;
    border-color: #ccc;
}
</style>
