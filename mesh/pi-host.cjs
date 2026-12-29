require("./native-pi.js");
const readline=require("node:readline");
(async()=>{
  for await (const line of readline.createInterface({input:process.stdin})){
    try{console.log(JSON.stringify(await globalThis.qiloStep(JSON.parse(line))))}
    catch{console.log('{"type":"failed"}')}
  }
})();
