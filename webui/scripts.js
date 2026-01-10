let pyodide = null;
let designContent = null;
const stdoutBuffer = [];
const stderrBuffer = [];

const initPyodide = async () => {
    const _pyodide = await loadPyodide();
    _pyodide.FS.mkdir('libs');
    const files = [
        'build_seq.py',
        'detect_lattice.py',
        'cadnano_oxDNA.py',
        'seq_helper.py',
        'libs/base.py',
        'libs/cadnano_utils.py',
        'libs/utils.py',
    ];
    await Promise.all(files.map(async file => {
        try {
            const response = await fetch(`../src/${file}`);
            _pyodide.FS.writeFile(file, new Uint8Array(await response.arrayBuffer()));
        } catch (e) {
            console.error(file, e);
        }
    }));
    stderrBuffer.length = 0;
    stderrBuffer.length = 0;
    _pyodide.setStdout({ batched: s => stdoutBuffer.push(s) });
    _pyodide.setStderr({ batched: s => stderrBuffer.push(s) });
    pyodide = _pyodide;
}
initPyodide().then(() => runner());

const sleep = timeout => new Promise(r => setTimeout(r, timeout));

const queue = [];
const runner = async () => {
    while (true) {
        if (!queue.length) {
            await sleep(100);
        } else {
            const [[args, resolve, reject]] = queue.splice(0, 1);
            console.log(args, resolve, reject);
            try {
                pyodide.FS.writeFile('design.json', designContent, { encoding: "utf8" });
                pyodide.globals.set('exec_args', args);
                resolve([
                    await pyodide.runPythonAsync(`
                        import sys
                        sys.argv = exec_args.to_py()
                        success = True
                        try:
                            with open(sys.argv[0], 'r') as f:
                                __file__ = sys.argv[0]
                                exec(compile(f.read(), sys.argv[0], "exec"))
                        except (SystemExit, Exception) as e:
                            if str(e) != '0':
                                import traceback
                                print(traceback.format_exc(), file=sys.stderr)
                                success = False
                        success
                    `),
                    stdoutBuffer.splice(0, stdoutBuffer.length).join('\n'),
                    stderrBuffer.splice(0, stderrBuffer.length).join('\n')]);
            } catch (e) {
                console.error(e);
                try {
                    reject(e);
                } catch (e) {
                    console.error(e);
                }
            }
        }
    }
}
const runScript = (...args) => new Promise((resolve, reject) => {
    queue.push([args, resolve, reject])
});

setDesignFileContent = (json_string) => {
    designContent = json_string;
}

detectLattice = async () => {
    const [success, stdout, stderr] = await runScript('detect_lattice.py', 'design.json');
    console.log(success, stdout, stderr);
    return [success ? stdout : 'unknown', stderr];
}

detectScaffolds = async () => {
    const [success, stdout, stderr] = await runScript('seq_helper.py');
    console.log(success, stdout, stderr);
    return [JSON.parse(success ? stdout : '{"unknown": 0}'), stderr];
}

runConverter = async (lattice, sequences, consoleHandler) => {
    await initPyodide();  // reset environment
    const args = ['cadnano_oxDNA.py', 'design.json', lattice];
    if (Object.keys(sequences).length) {
        const [success, stdout, stderr] = await runScript('seq_helper.py', JSON.stringify(sequences));
        console.log(success, stdout, stderr);
        if (stderr) {
            consoleHandler(stderr);
        }
        if (success) {
            args.push('-q', 'seq.txt');
        }
    }

    await pyodide.loadPackage("numpy");  // ensure that numpy is loaded
    const [success, stdout, stderr] = await runScript(...args);
    return [success, stdout, stderr];
}