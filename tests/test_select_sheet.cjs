// Themed <select> picker: touch opens a bottom sheet, mouse on desktop opens a popover; both drive the real <select>.
const {chromium}=require('playwright');
const {resolve}=require('path');
const assert=require('node:assert/strict');
const assets=resolve(__dirname,'../android/app/src/main/assets');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']});
 try{
  const errors=[];
  const phone=await browser.newContext({viewport:{width:360,height:780},hasTouch:true,isMobile:true,colorScheme:'dark'});
  await phone.route('https://app.local/**',route=>route.fulfill({path:resolve(assets,new URL(route.request().url()).pathname.slice(1))}));
  await phone.addInitScript(()=>{window.CanAndroid={networkState(){},scan(){}}});
  const page=await phone.newPage();page.on('pageerror',e=>errors.push(e.message));
  await page.goto('https://app.local/index.html');
  await page.evaluate(()=>{window.changes=[];document.addEventListener('change',e=>e.target.id==='watchProfile'&&changes.push(e.target.value))});
  await page.locator('#rosterAdd').tap();
  await page.locator('#watchProfile').tap();
  assert.ok(await page.evaluate(()=>SelectSheet.isOpen()),'tap opens the sheet');
  assert.ok(await page.locator('.select-sheet:not(.select-sheet-popover) .select-sheet-title').isVisible());
  const groups=await page.locator('.select-sheet-group').allTextContents();
  assert.deepEqual(groups,await page.evaluate(()=>[...watchProfile.querySelectorAll('optgroup')].map(g=>g.label)));
  assert.equal(await page.locator('.select-sheet-option[aria-selected="true"]').textContent(),await page.evaluate(()=>watchProfile.selectedOptions[0].textContent));
  // Theme tokens reach the panel: dark surface and accent ink on the selected row.
  // Glass starts at 强, so the panel is the dark surface frosted; with glass off it is the plain dark surface.
  const panelLook=()=>page.evaluate(()=>{const s=getComputedStyle(document.querySelector('.select-sheet-panel'));return[s.backgroundColor,s.backdropFilter.includes('blur')]});
  assert.deepEqual(await panelLook(),['color(srgb 0.109804 0.109804 0.117647 / 0.62)',true]);
  await page.evaluate(()=>setAppAppearance({glass:'off'}));
  assert.deepEqual(await panelLook(),['rgb(28, 28, 30)',false]);
  await page.evaluate(()=>setAppAppearance({glass:'strong'}));
  await page.locator('.select-sheet-option',{hasText:'GM6020'}).tap();
  assert.equal(await page.evaluate(()=>watchProfile.value),'gm6020');
  assert.deepEqual(await page.evaluate(()=>changes),['gm6020']);
  assert.ok(!(await page.evaluate(()=>SelectSheet.isOpen())));
  // Tapping the backdrop closes without changing the value.
  await page.locator('#watchProfile').tap();
  await page.mouse.click(180,40);
  assert.ok(!(await page.evaluate(()=>SelectSheet.isOpen())));
  assert.deepEqual(await page.evaluate(()=>changes),['gm6020']);
  // Keyboard: Space opens, arrows move, Enter picks; Escape closes.
  await page.locator('#watchProfile').focus();
  await page.keyboard.press(' ');
  assert.ok(await page.evaluate(()=>SelectSheet.isOpen()));
  await page.keyboard.press('ArrowDown');await page.keyboard.press('Enter');
  assert.equal(await page.evaluate(()=>changes.length),2);
  await page.keyboard.press(' ');await page.keyboard.press('Escape');
  assert.ok(!(await page.evaluate(()=>SelectSheet.isOpen())));
  assert.equal(await page.evaluate(()=>document.activeElement.id),'watchProfile');
  // Disabled options are listed but not selectable; scripts' hidden segmented selects are left alone.
  await page.evaluate(()=>{const s=document.createElement('select');s.id='probe';s.innerHTML='<option>a</option><option disabled>b</option>';document.querySelector('.app').prepend(s)});
  await page.locator('#probe').tap();await page.waitForTimeout(350);
  assert.equal(await page.locator('.select-sheet-option[aria-disabled="true"]').count(),1);
  await page.locator('.select-sheet-option[aria-disabled="true"]').tap({force:true});
  assert.ok(await page.evaluate(()=>SelectSheet.isOpen()&&probe.selectedIndex===0));
  await page.keyboard.press('Escape');
  assert.ok(await page.evaluate(()=>[...document.querySelectorAll('select.ios-segmented-native')].length>0));
  // A field disabled while its sheet is open: the rows that were live no longer change it.
  await page.evaluate(()=>{probe.innerHTML='<option>a</option><option>c</option>';probe.selectedIndex=0;window.probeChanges=0;probe.addEventListener('change',()=>probeChanges++)});
  await page.locator('#probe').tap();await page.waitForTimeout(350);
  await page.evaluate(()=>{probe.disabled=true});
  await page.locator('.select-sheet-option',{hasText:'c'}).tap();
  assert.ok(await page.evaluate(()=>!SelectSheet.isOpen()&&probe.selectedIndex===0&&probeChanges===0),'disabled field ignores a stale row');
  // An option disabled after the sheet opened is refused the same way.
  await page.evaluate(()=>{probe.disabled=false});
  await page.locator('#probe').tap();await page.waitForTimeout(350);
  await page.evaluate(()=>{probe.options[1].disabled=true});
  await page.locator('.select-sheet-option',{hasText:'c'}).tap();
  assert.ok(await page.evaluate(()=>!SelectSheet.isOpen()&&probe.selectedIndex===0&&probeChanges===0),'option disabled after opening');
  // Segmented buttons check the select live, even before the page re-syncs them.
  assert.ok(await page.evaluate(()=>{
   const s=document.getElementById('androidSendChannel');if(!s||!s._iosSegmented)return false;
   window.segChanges=0;s.addEventListener('change',()=>segChanges++);s.value='1';s.disabled=true;
   const b=s._iosSegmented.querySelector('button[data-value="2"]');b.click();
   const ok=s.value==='1'&&segChanges===0&&b.disabled;s.disabled=false;s._syncSegmented();return ok;
  }),'disabled segmented select');
  // Wi-Fi names that differ only in runs of spaces stay distinguishable in the sheet.
  await page.evaluate(()=>networkEvent('hostWifiScan',{scanning:false,rows:[{ssid:'Lab A',rssi:-40,secure:true},{ssid:'Lab  A',rssi:-40,secure:true}]}));
  await page.evaluate(()=>SelectSheet.open(document.getElementById('wifiNetworks')));
  const wifiRows=await page.locator('.select-sheet-option').evaluateAll(rows=>rows.map(r=>r.innerText));
  assert.equal(wifiRows.length,3);
  assert.ok(wifiRows[1].startsWith('Lab A ')&&wifiRows[2].startsWith('Lab  A '),'runs of spaces kept: '+JSON.stringify(wifiRows));
  await page.keyboard.press('Escape');

  const desktop=await browser.newContext({viewport:{width:1200,height:800},colorScheme:'light'});
  await desktop.route('https://app.local/**',route=>route.fulfill({path:resolve(assets,new URL(route.request().url()).pathname.slice(1))}));
  await desktop.addInitScript(()=>{window.CanAndroid={networkState(){},scan(){}}});
  const wide=await desktop.newPage();wide.on('pageerror',e=>errors.push(e.message));
  await wide.goto('https://app.local/index.html');
  await wide.locator('#connectionMode').click();
  assert.ok(await wide.locator('.select-sheet-popover .select-sheet-panel').isVisible(),'mouse opens a popover');
  const field=await wide.locator('#connectionMode').boundingBox(),panel=await wide.locator('.select-sheet-panel').boundingBox();
  assert.ok(panel.y>=field.y+field.height&&Math.abs(panel.x-field.x)<2,'popover sits under the field');
  await wide.mouse.click(field.x+field.width/2,field.y+field.height/2);
  assert.ok(!(await wide.evaluate(()=>SelectSheet.isOpen())),'clicking the field again closes it');
  assert.deepEqual(errors,[]);
  console.log('PASS: themed select sheet/popover mirrors options and groups, fires change, supports keyboard, disabled options and backdrop dismiss.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
