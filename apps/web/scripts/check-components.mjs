import { readdir, readFile } from 'node:fs/promises';
import { join } from 'node:path';
async function check(directory){
 for(const file of await readdir(directory,{withFileTypes:true})){
  const path=join(directory,file.name);
  if(file.isDirectory()) {await check(path);continue;}
  if(!file.name.endsWith('.tsx')||file.name.includes('.test.'))continue;
  const source=await readFile(path,'utf8');
  const declarations=[...source.matchAll(/(?:export\s+(?:default\s+)?)?function\s+([A-Z]\w*)\s*\(/g)];
  if(declarations.length>1)throw new Error(`${path}: put each component in its own file (${declarations.map(m=>m[1]).join(', ')})`);
 }
}
await check('src');
console.log('One component definition per file verified.');
