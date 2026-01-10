const element = (id) => document.querySelector(`#${id}`)

const resetLatticeRadio = () => {
    element('sq').disabled = true;
    element('hc').disabled = true;
    element('sq').checked = false;
    element('hc').checked = false;
}

const appendConsole = (text) => {
    if (text) {
        element('console').innerHTML += `${text}\n`;
    }
}

handleFileChange = async () => {
    const file = element('design').files[0];
    console.log('file change', file);
    element('console').innerHTML = '';
    if (file) {
        setDesignFileContent(await file.text());

        resetLatticeRadio();
        const [lattice, err] = await detectLattice();
        appendConsole(err);
        switch (lattice) {
            case 'sq':
                element('sq').checked = true;
                break;
            case 'hc':
                element('hc').checked = true;
                break;
            default:
                element('sq').disabled = false;
                element('hc').disabled = false;
        }
        handleLatticeChange();

        const [scaffolds, err2] = await detectScaffolds();
        appendConsole(err2);
        console.log('scaffolds', await detectScaffolds());

        element('scaffold-field').innerHTML = '';
        Object.entries(scaffolds).forEach(([k, v]) => addScafFields(k, v));
    } else {
        resetLatticeRadio();
        element('generate').disabled = true;
    }
}

handleLatticeChange = () => {
    console.log('radio change', element('sq').checked, element('hc').checked);
    element('generate').disabled = !(element('sq').checked || element('hc').checked);
}

const makeBuiltin = (size) => {
    return Object.entries(commonScaffolds).filter(([_, v]) => v.length >= size).map(([k, _]) => `
        <option value="${k}">${k}</option>
    `).join('');
}

const addScafFields = (scaffold, size) => {
    const escaped = scaffold.replace('[', '_').replace(']', '');
    element('scaffold-field').innerHTML += `
    <fieldset id="scaffold-field-${scaffold}">
        <legend>scaffold ${scaffold} (${size} bases)</legend>
        <select name="${scaffold}" id="scaffold-${escaped}">
            <option value="random">Random sequence</option>
            ${makeBuiltin(size)}
            <option value="custom">Custom sequence</option>
        </select>
        <br>
        <textarea id="custom-sequence-${escaped}" style="display: none"></textarea>
    </fieldset>`
    element(`scaffold-${escaped}`).onchange = handleSelectChange;
}

const handleSelectChange = (event) => {
    const target = event.target;
    console.log('select changed', target.value);
    if (target.value === 'custom') {
        target.parentElement.querySelector('textarea').style.display = null;
    } else {
        target.parentElement.querySelector('textarea').style.display = 'none';
    }
}

handleGenerate = async () => {
    const lattice = element('sq').checked ? 'sq' : 'he';
    const sequences = Object.fromEntries(
        Array.prototype.slice.call(element('scaffold-field').querySelectorAll('select')).map(e => {
            if (e.value === 'custom') {
                return [e.name, e.parentElement.querySelector('textarea').value];
            }
            return [e.name, commonScaffolds[e.value]];
        }).filter(([_, v]) => !!v)
    );
    console.log('lattice', lattice)
    console.log('sequences', sequences);
    try {
        element('generate').disabled = true;
        appendConsole('============================');
        appendConsole('cadnano_oxDNA job takes a while, it is normal that webpage is FROZEN while it is going...');
        appendConsole('============================');
        const [success, stdout, stderr] = await runConverter(lattice, sequences, (...lines) => {
            if (!lines.length) {
                return;
            }
            element('console').innerHTML += `${lines.join('\n')}\n`;
        });
        appendConsole(stdout);
        appendConsole(stderr);
        if (success) {
            downloadFromFs('design.json.oxdna', `${element('design').files[0].name}.oxdna`);
            downloadFromFs('design.json.top', `${element('design').files[0].name}.top`);
        }
    } finally {
        handleLatticeChange();
    }
}

const downloadFromFs = (path, filename) => {
    try {
        const content = pyodide.FS.readFile(path);
        const blob = new Blob([content], { type: 'application/octet-stream' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
    } catch (e) {
        console.error("Download failed", e);
        element('console').innerHTML += `Error downloading ${filename}: ${e.message}\n`;
    }
}

