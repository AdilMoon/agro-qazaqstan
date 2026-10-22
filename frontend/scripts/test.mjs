import ts from 'typescript';
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve,dirname,basename} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';

const root=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const tempRoot=resolve(tmpdir());
const output=await mkdtemp(join(tempRoot,'agro-front-tests-'));
try {
  for(const name of ['api','workspaceSession','comparison','planning','satelliteCatalog']){
    const input=await readFile(join(root,'src',name+'.ts'),'utf8');
    const {outputText}=ts.transpileModule(input,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}});
    await writeFile(join(output,name+'.mjs'),outputText.replaceAll("from './api'","from './api.mjs'"));
  }
  const child=spawnSync(process.execPath,['--test','tests/workspaceSession.test.mjs','tests/comparison.test.mjs','tests/planning.test.mjs','tests/satelliteCatalog.test.mjs'],{
    cwd:root,stdio:'inherit',env:{...process.env,AGRO_TEST_BUILD_DIR:output}
  });
  process.exitCode=child.status??1;
} finally {
  if(dirname(resolve(output))===tempRoot&&basename(output).startsWith('agro-front-tests-')){
    await rm(output,{recursive:true,force:true});
  }
}
