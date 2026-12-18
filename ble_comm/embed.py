from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text(encoding='utf8')
if '<!-- Sarathi BLE -->' in s:
 s=s.split('<!-- Sarathi BLE -->')[0]+'''  </body>
</html>'''
else:
 s=s.replace('<section class="status-grid"', '''<section class="stat-card" aria-label="Local Bluetooth">
        <strong>Bluetooth cane</strong>
        <button type="button" id="ble-pair">Connect cane</button>
        <button type="button" id="ble-stop" style="background:#9a172f;color:white">Stop drive</button>
        <div id="ble-state">Disconnected</div>
      </section>
      <section class="status-grid"''').replace('Cane &amp; Lights','Cloud / demo state').replace('"Haptic-Only"','"Drive off"')
 s=s.replace('if (navSelectionId !== null && option) {',r'''if (window.caneBLE && /^(?:(?:stop|disable|disarm)(?: the)? (?:cane|motors?|drive)|disarm)[.!?]?$/i.test(cleanQ.trim())) {
            result = {action:"cane", params:{type:"disarm"}};
          } else if (window.caneBLE?.active() && /^(?:cane status|sensor status)[.!?]?$/i.test(cleanQ.trim())) {
            result = {action:"cane", params:{type:"status"}};
          } else if (navSelectionId !== null && option) {''')
 s=s.replace('            const rc = await fetch("/api/cane", {','''            if (window.caneBLE && sub === "disarm") {
              spoken = window.caneBLE.stop();
            } else if (window.caneBLE?.active() && sub === "status") {
              spoken = window.caneBLE.status();
            } else {
            const rc = await fetch("/api/cane", {''',1).replace('spoken = cdata.spoken || spoken;','spoken = cdata.spoken || spoken;\n            }',1)
assert 'spoken = window.caneBLE.stop()' in s
p.write_text(s.replace('  </body>','<!-- Sarathi BLE -->\n    <script>\n'+Path(__file__).with_name('phone.js').read_text()+'</script>\n  </body>'),encoding='utf8')
