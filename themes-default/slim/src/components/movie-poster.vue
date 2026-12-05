<template>
    <div class="movie-artwork">
        <img v-if="src && !failed" :src="src" alt="" loading="lazy" @error="failed = true">
        <div v-else class="movie-artwork-empty" aria-hidden="true">
            <span class="glyphicon glyphicon-film" />
            <span>No poster available</span>
        </div>
    </div>
</template>

<script>
export default {
    name: 'movie-poster',
    props: { src: { type: String, default: null } },
    data() {
        return { failed: false };
    },
    watch: {
        src() {
            this.failed = false;
        }
    }
};
</script>

<style scoped>
.movie-artwork {
    position: relative;
    aspect-ratio: 2 / 3;
    width: 100%;
    overflow: hidden;
    border-radius: 6px;
    background: #30363b;
}

.movie-artwork img {
    display: block;
    width: 100%;
    height: 100%;
    object-fit: cover;
}

.movie-artwork-empty {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 16px;
    padding: 12px;
    color: #c6ced4;
    text-align: center;
    font-size: 12px;
    background: linear-gradient(145deg, #363f45, #242a2f);
}

.movie-artwork-empty .glyphicon {
    font-size: 36px;
}
</style>
