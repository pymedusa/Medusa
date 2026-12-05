<template>
    <fieldset class="movie-settings" :disabled="disabled">
        <legend class="sr-only">Library preferences</legend>
        <div class="movie-setting-row">
            <label for="movie-root">Movie library folder</label>
            <input id="movie-root" :value="value.libraryRoot" list="movie-roots" type="text" class="form-control" required
                   placeholder="/media/movies" @input="change('libraryRoot', $event.target.value)">
            <datalist id="movie-roots"><option v-for="root in roots" :key="root" :value="root" /></datalist>
            <p class="movie-setting-help">Choose an existing folder on the server.</p>
        </div>
        <label for="movie-monitored" class="movie-monitor-row">
            <span>Monitor this movie<small>Include in future automatic searches.</small></span>
            <input id="movie-monitored" :checked="value.monitored" type="checkbox" @change="change('monitored', $event.target.checked)">
        </label>
        <div class="movie-quality-fields">
            <div class="movie-setting-row">
                <details class="movie-quality-picker">
                    <summary>Allowed qualities <span>{{ value.quality.allowed.length }} selected</span></summary>
                    <div id="movie-qualities" class="movie-quality-options" role="group" aria-label="Allowed qualities">
                        <label v-for="quality in qualities" :key="quality.id" :for="`movie-quality-${quality.id}`">
                            <input :id="`movie-quality-${quality.id}`" type="checkbox" :checked="value.quality.allowed.includes(quality.id)"
                                   @change="setQuality(quality.id, $event.target.checked)">
                            {{ quality.name }}
                        </label>
                    </div>
                </details>
                <p v-if="!value.quality.allowed.length" role="alert" class="movie-quality-error">Choose at least one quality.</p>
                <p v-else class="movie-setting-help">{{ allowedQualities.map(quality => quality.name).join(', ') }}</p>
            </div>
            <div class="movie-setting-row">
                <label for="movie-cutoff">Upgrade cutoff</label>
                <select id="movie-cutoff" :value="value.quality.cutoff === null ? '' : value.quality.cutoff" class="form-control"
                        @change="setCutoff($event.target.value)">
                    <option value="">No cutoff</option>
                    <option v-for="quality in allowedQualities" :key="quality.id" :value="quality.id">{{ quality.name }}</option>
                </select>
                <p class="movie-setting-help">Stop upgrading at this quality.</p>
            </div>
        </div>
    </fieldset>
</template>

<script>
export default {
    name: 'movie-settings',
    props: {
        value: { type: Object, required: true },
        roots: { type: Array, default: () => [] },
        qualities: { type: Array, default: () => [] },
        disabled: Boolean
    },
    computed: {
        allowedQualities() {
            return this.qualities.filter(quality => this.value.quality.allowed.includes(quality.id));
        }
    },
    methods: {
        change(key, value) {
            this.$emit('input', { ...this.value, [key]: value });
        },
        setQuality(id, selected) {
            const selectedIds = selected ? [...this.value.quality.allowed, id] : this.value.quality.allowed.filter(value => value !== id);
            const allowed = this.qualities.filter(quality => selectedIds.includes(quality.id)).map(quality => quality.id);
            const cutoff = allowed.includes(this.value.quality.cutoff) ? this.value.quality.cutoff : null;
            this.change('quality', { allowed, cutoff });
        },
        setCutoff(value) {
            this.change('quality', { ...this.value.quality, cutoff: value === '' ? null : Number(value) });
        }
    }
};
</script>

<style scoped>
.movie-settings {
    min-width: 0;
    margin: 0;
    padding: 0;
    border: 0;
}

.movie-setting-row {
    min-width: 0;
}

.movie-setting-row > label {
    display: block;
    margin: 0 0 8px;
    color: var(--movie-text);
    font-size: 13px;
    font-weight: 600;
}

.movie-settings .form-control {
    width: 100%;
    height: 40px;
    min-width: 0;
    padding: 8px 12px;
    border: 1px solid var(--movie-border);
    border-radius: 4px;
    color: var(--movie-text);
    background: var(--movie-input);
    box-shadow: none;
    font-size: 13px;
}

.movie-settings input:focus-visible,
.movie-settings select:focus-visible,
.movie-settings summary:focus-visible {
    outline: 2px solid #68ad88;
    outline-offset: 3px;
}

.movie-setting-help {
    margin: 8px 0 0;
    font-size: 12px;
    line-height: 1.5;
    color: var(--movie-muted);
}

.movie-monitor-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 20px;
    padding: 18px 0;
    margin: 18px 0;
    border-top: 1px solid var(--movie-border);
    border-bottom: 1px solid var(--movie-border);
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
}

.movie-monitor-row small {
    display: block;
    margin-top: 4px;
    color: var(--movie-muted);
    font-size: 12px;
    font-weight: 400;
}

.movie-settings input[type="checkbox"] {
    width: 17px;
    height: 17px;
    margin: 0;
    accent-color: #41966a;
    flex-shrink: 0;
}

.movie-quality-fields {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 20px;
}

.movie-quality-picker {
    border: 1px solid var(--movie-border);
    border-radius: 4px;
    background: var(--movie-input);
}

.movie-quality-picker summary {
    padding: 11px 12px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
}

.movie-quality-picker summary > span {
    margin-left: 8px;
    color: var(--movie-muted);
    font-weight: 400;
    font-size: 12px;
}

.movie-quality-options {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 12px 16px;
    padding: 16px;
    border-top: 1px solid var(--movie-border);
}

.movie-quality-options label {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0;
    font-weight: 400;
    font-size: 12px;
    cursor: pointer;
}

.movie-quality-error {
    margin-top: 8px;
    color: #e89b96;
    font-size: 12px;
}
</style>
