// Run in a tooling environment with mermaid 11 and playwright-core.
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const {chromium} = require('playwright-core');
process.chdir(process.argv[3] || __dirname);
const hash = text => crypto.createHash('sha256').update(text).digest('hex');
(async()=>{
  const browser=await chromium.launch({executablePath:process.argv[2]});
  try {
    const page=await browser.newPage();
    await page.route('**/*',route=>route.abort());
    await page.addScriptTag({path:path.join(path.dirname(require.resolve('mermaid')),'mermaid.min.js')});
    await page.evaluate(()=>mermaid.initialize({startOnLoad:false,securityLevel:'strict',htmlLabels:false,theme:'base',themeVariables:{fontFamily:'Arial, sans-serif',primaryColor:'#e2f2ed',primaryTextColor:'#123a39',primaryBorderColor:'#27877b',lineColor:'#456b72',secondaryColor:'#ffefcd',tertiaryColor:'#eaf0fa',clusterBkg:'#f3f7fa',edgeLabelBackground:'#ffffff'},flowchart:{htmlLabels:false,curve:'basis'}}));
    const views=JSON.parse(fs.readFileSync('views.json','utf8'));
    const zlib=require('node:zlib');
    const files={};
    for(const v of views){
      if(!/^[a-z0-9-]+$/.test(v.id))throw Error('Invalid view ID');
      const base='diagrams/'+v.id;
      const src=fs.readFileSync(base+'.mmd','utf8');
      const svg=await page.evaluate(async src=>(await mermaid.render('diagram',src)).svg,src);
      if(!svg.includes('viewBox')||svg.includes('Syntax error'))throw Error(v.id);
      fs.writeFileSync(base+'.svg',svg);
      for(const [ext,content] of Object.entries({svg,mmd:src})){
        const raw=Buffer.from(content);
        files[v.id+'.'+ext]={crc:zlib.crc32(raw),size:raw.length,compressed:zlib.deflateRawSync(raw).toString('base64')};
      }
      v.hash=hash(src);
    }
    const project=process.argv[3]?JSON.parse(fs.readFileSync('plan.json','utf8')).answers:null;
    const rev=hash(JSON.stringify(project?[project,views]:views));
    if(project) fs.writeFileSync('review-manifest.json',JSON.stringify({
      revision:rev,hashes:Object.fromEntries(views.map(v=>[v.id,v.hash]))
    }));
    let template=fs.readFileSync(path.join(__dirname,'template.html'),'utf8');
    if(process.argv[3]) template=template.replace('الرسومات في هذا المثال تخصّ AgentC.','المخططات مستندة لإجابات المشروع، وبتحتاج مراجعتك.').replace('مخاطرة محتملة','نقطة للمراجعة');
    const html=template.replace('__REV__',rev).replace('__VIEWS__',()=>JSON.stringify(views).replaceAll('<','\\u003c')).replace('__FILES__',()=>JSON.stringify(files));
    const name=project?project.name.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;'):'AgentC';
    fs.writeFileSync('index.html',html.replace('<b>AgentC</b>',()=>'<b>'+name+'</b>'));
    console.log(views.length,'views',rev);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
