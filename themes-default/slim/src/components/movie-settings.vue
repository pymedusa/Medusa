<template>
    <fieldset class="movie-settings" :disabled="disabled">
        <legend>Library preferences</legend>
        <label for="movie-root">Movie library folder on the server</label>
        <input id="movie-root" :value="value.libraryRoot" list="movie-roots" type="text" class="form-control" required
               @input="change('libraryRoot', $event.target.value)">
        <datalist id="movie-roots">
            <option v-for="root in roots" :key="root" :value="root" />
        </datalist>
        <label for="movie-monitored">
            <input id="movie-monitored" :checked="value.monitored" type="checkbox" @change="change('monitored', $event.target.checked)">
            Monitored
        </label>
        <p>Monitoring is saved for future automation. Automatic movie downloads are not available yet.</p>
        <label for="movie-qualities">Allowed qualities (select one or more)</label>
        <select id="movie-qualities" multiple required class="form-control" size="6"
                @change="setQualities($event)">
            <option v-for="quality in qualities" :key="quality.id" :value="quality.id" :selected="value.quality.allowed.includes(quality.id)">{{ quality.name }}</option>
        </select>
        <label for="movie-cutoff">Stop future upgrades at</label>
        <select id="movie-cutoff" :value="value.quality.cutoff === null ? '' : value.quality.cutoff" class="form-control"
                @change="setCutoff($event.target.value)">
            <option value="">No cutoff</option>
            <option v-for="quality in allowedQualities" :key="quality.id" :value="quality.id">{{ quality.name }}</option>
        </select>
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
        setQualities(event) {
            const allowed = [...event.target.options].filter(option => option.selected).map(option => Number(option.value));
            const cutoff = allowed.includes(this.value.quality.cutoff) ? this.value.quality.cutoff : null;
            this.change('quality', { allowed, cutoff });
        },
        setCutoff(value) {
            this.change('quality', { ...this.value.quality, cutoff: value === '' ? null : Number(value) });
        }
    }
};
</script>
