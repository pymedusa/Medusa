import { defineConfig } from 'orval';
export default defineConfig({medusa:{input:{target:'./openapi.json',filters:{tags:['config','series','stats']}},output:{target:'./src/generated/api.ts',schemas:'./src/generated/models',client:'react-query',mode:'single',override:{mutator:{path:'./src/lib/orval-fetch.ts',name:'orvalFetch'}}}}});
