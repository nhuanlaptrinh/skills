// load the 9router CLI API client and expose its internal makeRequest (same auth the 9router CLI uses)
const Module=require("module"),fs=require("fs"),p="/usr/lib/node_modules/9router/src/cli/api/client.js";
const m=new Module(p,module);m.filename=p;m.paths=Module._nodeModulePaths(require("path").dirname(p));
m._compile(fs.readFileSync(p,"utf8")+"\nmodule.exports.makeRequest=makeRequest;",p);
module.exports=m.exports;
