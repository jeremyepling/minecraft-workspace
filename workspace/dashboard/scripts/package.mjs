// Only run in the linked, private Sites checkout. Site-specific settings stay there.
import fs from 'node:fs';
if(!JSON.parse(fs.readFileSync('.openai/hosting.json','utf8')).project_id)
 throw new Error('Open the linked private Site before packaging');
for(const name of ['.openai','server','drizzle']) fs.mkdirSync('dist/'+name,{recursive:true});
fs.copyFileSync('worker/index.js','dist/server/index.js');
fs.copyFileSync('.openai/hosting.json','dist/.openai/hosting.json');
for(const file of fs.readdirSync('drizzle').filter(f=>f.endsWith('.sql')))
 fs.copyFileSync('drizzle/'+file,'dist/drizzle/'+file);
