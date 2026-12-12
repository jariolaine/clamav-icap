const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const plugin = path.join(__dirname, '..');
const application = path.join(plugin, '../test-app/icap-upload-test');
const exported = path.join(application,
  'shared-components/plugins/dynamic-action/icapUploadErrorHandler');
const read = (file) => fs.readFileSync(file, 'utf8');
const sql = read(path.join(plugin,
  'dist/dynamic_action_plugin_fi_jaris_icap_upload_error_handler.sql'));
const apx = read(path.join(exported, 'plugin.apx'));
const attributes = read(path.join(exported, 'custom-attributes.apx'));
const names = ['icap-upload-errors.js', 'icap-upload-errors.min.js'];

// Decode the native SQL export's hex chunks, respecting file boundaries and
// chunk order. Fail explicitly if the export format changes.
function decodeFiles(source) {
  const files = new Map();
  const blocks = source.split(/wwv_flow_imp\.g_varchar2_table\s*:=\s*wwv_flow_imp\.empty_varchar2_table\s*;/i).slice(1);
  for (const block of blocks) {
    const match = block.match(/\bcreate_plugin_file\s*\(([\s\S]*?)\);/i);
    assert.ok(match, 'missing create_plugin_file call');
    const name = match[1].match(/\bp_file_name\s*=>\s*'([^']+)'/i);
    assert.ok(name, 'missing plug-in filename');
    const chunks = [...block.slice(0, match.index).matchAll(
      /wwv_flow_imp\.g_varchar2_table\((\d+)\)\s*:=\s*'([0-9a-f]+)'\s*;/gi)];
    assert.ok(chunks.length, `missing hex chunks for ${name[1]}`);
    chunks.forEach((chunk, index) => {
      assert.equal(Number(chunk[1]), index + 1, `chunk order: ${name[1]}`);
      assert.equal(chunk[2].length % 2, 0, `invalid hex: ${name[1]}`);
    });
    assert.ok(!files.has(name[1]), `duplicate asset: ${name[1]}`);
    files.set(name[1], Buffer.from(chunks.map(chunk => chunk[2]).join(''), 'hex'));
  }
  return files;
}

const assets = decodeFiles(sql);
test('SQL export contains exactly the expected JavaScript assets', () => {
  assert.deepEqual([...assets.keys()].sort(), [...names].sort());
});
for (const name of names) {
  test(`${name}: source, SQL and APEXlang bytes match`, () => {
    const source = fs.readFileSync(path.join(plugin, 'src/js', name));
    assert.ok(source.equals(assets.get(name)), `${name}: SQL differs from source`);
    assert.ok(source.equals(fs.readFileSync(path.join(exported, 'static-files', name))),
      `${name}: APEXlang differs from source`);
  });
}

// Compare PL/SQL tokens rather than formatting; preserve string literals and
// ignore comments. Allow the development procedure's standalone wrapper.
function procedureTokens(source) {
  return source.replace(/^\s*create\s+or\s+replace\s+/i, '')
    .replace(/\/\s*$/, '').match(/--[^\r\n]*|\/\*[\s\S]*?\*\/|'(?:''|[^'])*'|\w+|\S/g)
    .filter(token => !token.startsWith('--') && !token.startsWith('/*'))
    .map(token => /^as$/i.test(token) ? 'is' : token.startsWith("'") ? token : token.toLowerCase());
}

test('render procedure is consistent across the three sources', () => {
  const sqlCode = sql.match(/,p_plsql_code=>wwv_flow_string\.join\(wwv_flow_t_varchar2\(\s*([\s\S]*?)\)\)\s*,p_api_version/i);
  assert.ok(sqlCode, 'SQL render procedure not found');
  const decoded = [...sqlCode[1].matchAll(/'((?:''|[^'])*)'/g)]
    .map(match => match[1].replace(/''/g, "'")).join('\n');
  const apxCode = apx.match(/plsqlCode:\s*```plsql\s*([\s\S]*?)```/);
  assert.ok(apxCode, 'APEXlang render procedure not found');
  const source = procedureTokens(read(path.join(plugin, 'src/database/render-icap-upload-errors.sql')));
  assert.deepEqual(procedureTokens(decoded), source, 'SQL procedure differs');
  assert.deepEqual(procedureTokens(apxCode[1]), source, 'APEXlang procedure differs');
});

test('plug-in identity, version and callback metadata match', () => {
  const version = sql.match(/,p_version_identifier=>'([^']+)'/);
  assert.ok(version, 'SQL version not found');
  assert.equal(apx.match(/^\s*version:\s*(\S+)\s*$/m)?.[1], version[1]);
  assert.match(sql, /,p_name=>'FI\.JARIS\.ICAP_UPLOAD_ERROR_HANDLER'/);
  assert.match(apx, /staticId: FI\.JARIS\.ICAP_UPLOAD_ERROR_HANDLER/);
  assert.match(sql, /,p_apexlang_name=>'icapUploadErrorHandler'/);
  assert.match(apx, /^plugin icapUploadErrorHandler \(/m);
  assert.match(sql, /,p_api_version=>3/);
  assert.match(sql, /,p_render_function=>'render_icap_upload_errors'/);
  assert.match(apx, /renderProcedureName: render_icap_upload_errors/);
  assert.match(sql, /,p_standard_attributes=>'ITEM:JQUERY_SELECTOR'/);
  assert.match(apx, /standardAttributes:\s*\[\s*forItem\s+forJquerySelector\s*\]/);
  assert.match(sql, /,p_javascript_file_urls=>'#PLUGIN_FILES#icap-upload-errors#MIN#\.js'/);
  assert.match(apx, /fileUrls: #PLUGIN_FILES#icap-upload-errors#MIN#\.js/);
});

test('single required application-level Error Message attribute is preserved', () => {
  assert.equal([...sql.matchAll(/\bcreate_plugin_attribute\s*\(/g)].length, 1);
  assert.equal([...attributes.matchAll(/^customAttribute\s+/gm)].length, 1);
  assert.match(sql, /,p_attribute_scope=>'APPLICATION'/);
  assert.match(sql, /,p_static_id=>'error-message'/);
  assert.match(sql, /,p_apexlang_name=>'errorMessage'/);
  assert.match(sql, /,p_is_required=>true/);
  assert.match(attributes, /^customAttribute error-message \(/m);
  assert.match(attributes, /apexlangName: errorMessage/);
  assert.match(attributes, /scope: app/);
  assert.match(attributes, /required: true/);
  assert.equal(attributes.match(/^\s*value: (.+)$/m)?.[1],
    sql.match(/,p_default_value=>'([^']+)'/)?.[1]);
});

test('showcase includes a page-local action targeting its native file item', () => {
  const page = read(path.join(application, 'pages/p00002-plugin-showcase.apx'));
  assert.match(page, /pageItem P2_FILE \(\s*type: fileUpload/);
  assert.match(page, /dynamicAction icap-upload-error-handler \([\s\S]*?event: ready[\s\S]*?action: plugin\/icapUploadErrorHandler\s+affectedElements\s*\{\s*selectionType: items\s+items: P2_FILE\s*\}/);
  for (const name of ['p00000-global-page.apx', 'p00001-home.apx']) {
    assert.doesNotMatch(read(path.join(application, 'pages', name)), /action:\s*plugin\/icapUploadErrorHandler/);
  }
});
