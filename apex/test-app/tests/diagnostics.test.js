const { test } = require('node:test');
const assert = require('node:assert/strict');
const pathLib = require('node:path');
const appRoot = pathLib.join(__dirname, '../icap-upload-test');
for (const variant of ['antivirus-debug.js', 'antivirus-debug.min.js']) {
    const { readJson, requestPath, classify, summarize } = require(pathLib.join(appRoot, 'shared-components/static-files', variant));
    const label = name => variant + ': ' + name;
    const path = '/ords/wwv_flow.accept';
    const base = 'https://test.example/ords/r/workspace/test/home';
    const config = { enabled: true, path, status: 400, field: 'detail', value: 'File is infected' };
    function xhr(status, body, type = 'application/json', parsed) {
        return { status, responseText: body, responseJSON: parsed, getResponseHeader: () => type };
    }
    test(label('same origin POST only, omits query and fragment'), () => {
        assert.equal(requestPath({url: path + '?session=123#x', type: 'POST'}, base), path);
        assert.equal(requestPath({url: path, method: 'post'}, base), path);
        assert.equal(requestPath({url: path, type: 'GET'}, base), null);
        assert.equal(requestPath({url: 'https://evil.example' + path, type: 'POST'}, base), null);
    });
    test(label('JSON and problem JSON recognized; HTML and malformed responses not classified'), () => {
        assert.deepEqual(readJson(xhr(400, '{"detail":"File is infected"}', 'application/problem+json; charset=UTF-8')), {detail:'File is infected'});
        for (const value of [xhr(400, '<h1>File is infected</h1>', 'text/html'), xhr(400, '{broken'), xhr(400, '[]'), xhr(400, 'null')]) {
            assert.equal(readJson(value), null);
            assert.equal(classify(value, path, config), false);
        }
    });
    test(label('exact configured error and path required'), () => {
        const response = xhr(400, '{"detail":"File is infected"}');
        assert.equal(classify(response, path, config), true);
        for (const change of [{enabled:false}, {path:''}, {path:'/ords/other'}, {status:500}, {status:200}, {field:'title'}, {value:''}, {value:'file is infected'}]) {
            assert.equal(classify(response, path, {...config,...change}), false);
        }
        assert.equal(classify(xhr(400, '{"detail":"Bad Request"}'), path, config), false);
        assert.equal(classify(xhr(503, '{"detail":"File is infected"}'), path, config), false);
        assert.equal(classify(xhr(200, '{"detail":"File is infected"}'), path, {...config,status:200}), false);
    });
    test(label('structured ORDS code can be configured explicitly'), () => {
        const response = xhr(400, '{"o:errorCode":"EXAMPLE_ONLY"}', 'application/json');
        assert.equal(classify(response, path, {...config,field:'o:errorCode',value:'EXAMPLE_ONLY'}), true);
        assert.equal(classify(response, path, config), false);
    });
    test(label('only own top-level string properties match'), () => {
        assert.equal(classify(xhr(400,'{"detail":{"message":"File is infected"}}'), path, config), false);
        const response = xhr(400,'{}','application/json', Object.create({detail:'File is infected'}));
        assert.equal(classify(response, path, config), false);
    });
    test(label('diagnostics exclude values by default and bound opt-in fields'), () => {
        const response = xhr(400, JSON.stringify({detail:'x'.repeat(500), secret:'abc'}));
        const quiet = summarize(response, false);
        assert.deepEqual(quiet.jsonFields,['detail','secret']);
        assert.equal(quiet.selectedValues, undefined);
        const expanded = summarize(response, true);
        assert.equal(expanded.selectedValues.detail.length, 300);
        assert.equal(expanded.selectedValues.secret, undefined);
    });

    test(label('browser event wiring observes native submission and renders only a configured error'), () => {
        const vm = require('node:vm');
        const fs = require('node:fs');
        const document = {baseURI:base};
        const elements = Object.fromEntries([
            'icap-diagnostic-output','icap-enable-matching','icap-match-path',
            'icap-match-status','icap-match-field','icap-match-value',
            'icap-show-values','icap-rejection-message','icap-submit-ajax',
            'icap-submit-full','icap-clear-output'
        ].map(key => [key, {textContent:'',value:'',checked:false}]));
        document.getElementById = id => elements[id];
        elements['icap-enable-matching'].checked = true;
        elements['icap-match-path'].value = path;
        elements['icap-match-status'].value = '400';
        elements['icap-match-field'].value = 'detail';
        elements['icap-match-value'].value = 'File is infected';
        elements['icap-rejection-message'].textContent = 'File rejected by antivirus scanning.';
        const handlers = new Map();
        function jquery(target) {
            if (!handlers.has(target)) handlers.set(target, new Map());
            const map = handlers.get(target);
            return {
                off(name) {
                    for (const key of map.keys()) {
                        if (key === name || (name.startsWith('.') && key.endsWith(name))) map.delete(key);
                    }
                    return this;
                },
                on(name, fn) { map.set(name, fn); return this; }
            };
        }
        function fire(target, name, ...args) {
            const map = handlers.get(target) || new Map();
            for (const [key, fn] of map) if (key.split('.')[0] === name) fn({}, ...args);
        }
        const errors = [], submissions = [], timers = [];
        let clears = 0;
        const flush = () => {
            const callbacks = timers.splice(0);
            callbacks.filter(timer => timer.delay === 0).forEach(timer => timer.fn());
        };
        const apex = {jQuery:jquery,gPageContext$:jquery(document),message:{clearErrors: ()=>{clears += 1;},showErrors: items=>errors.push(items)},page:{submit: args=>submissions.push(args)}};
        const sandbox = {document,apex,URL,setTimeout:(fn,delay)=>{timers.push({fn,delay}); return timers.length;}};
        // Static file is loaded before the page-load action; no DOM access at load.
        const context = vm.createContext(sandbox);
        const page = fs.readFileSync(require('node:path').join(__dirname, '../icap-upload-test/pages/p00001-home.apx'), 'utf8');
        const script = fs.readFileSync(pathLib.join(appRoot, 'shared-components/static-files', variant), 'utf8');
        const initializers = [...page.matchAll(/^\s*jsCode:\s*(ICAP_UPLOAD_TEST\.init\(\);)\s*$/gm)].map(m => m[1]);
        assert.equal(initializers.length, 1);
        const beforeLoad = document.getElementById;
        document.getElementById = () => { throw new Error('DOM accessed before page load'); };
        vm.runInContext(script, context);
        assert.equal(typeof sandbox.ICAP_UPLOAD_TEST.init, 'function');
        assert.equal(handlers.get(document)?.size || 0, 0);
        document.getElementById = beforeLoad;
        vm.runInContext(initializers[0], context);
        // Reinitialization replaces the namespaced listeners rather than duplicating them.
        vm.runInContext(initializers[0], context);
        fire(elements['icap-submit-ajax'],'click');
        fire(elements['icap-submit-full'],'click');
        assert.deepEqual(submissions.map(s=>s.reloadOnSubmit),['S','A']);
        const settings = {url:path,type:'POST'};
        const infected = xhr(400,'{"detail":"File is infected"}');
        fire(document,'ajaxSend',infected,settings);
        fire(document,'ajaxError',infected,settings);
        assert.equal(errors.length,0);
        fire(document,'apexpagesubmit','UPLOAD');
        const unrelated = xhr(400,'{"detail":"Bad Request"}');
        fire(document,'ajaxSend',unrelated,settings);
        fire(document,'ajaxError',unrelated,settings);
        fire(document,'ajaxComplete',unrelated,settings);
        assert.equal(errors.length,0);
        fire(document,'apexpagesubmit','UPLOAD');
        fire(document,'ajaxSend',infected,settings);
        fire(document,'ajaxError',infected,settings);
        fire(document,'ajaxComplete',infected,settings);
        assert.equal(errors.length,0); // Replacement is deferred until completion.
        assert.equal(clears,0);
        flush();
        assert.equal(clears,1);
        assert.equal(errors.length,1);
        assert.equal(errors[0][0].pageItem,'P1_FILE');
        assert.equal(errors[0][0].unsafe,true);
        assert.match(elements['icap-diagnostic-output'].textContent,/Native UPLOAD submit event/);
        assert.match(elements['icap-diagnostic-output'].textContent,/Replaced native error stack after matching upload completed/);
        // A later Ajax request cancels deferred replacement.
        fire(document,'apexpagesubmit','UPLOAD');
        fire(document,'ajaxSend',infected,settings);
        fire(document,'ajaxError',infected,settings);
        fire(document,'ajaxComplete',infected,settings);
        fire(document,'ajaxSend',unrelated,{url:'/ords/wwv_flow.ajax',type:'POST'});
        flush();
        assert.equal(clears,1);
        assert.equal(errors.length,1);
    });
}
