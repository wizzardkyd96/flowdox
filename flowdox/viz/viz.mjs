// Reads a DOT graph on stdin, writes the Graphviz layout as JSON on stdout. https://github.com/mdaines/viz-js
import { instance } from "@viz-js/viz";
let dot = ""; for await (const c of process.stdin) dot += c;
process.stdout.write(JSON.stringify((await instance()).renderJSON(dot)));
