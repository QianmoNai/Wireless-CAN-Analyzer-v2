// Desktop-only adjustments to the shared Android home page (home.html).
(() => {
 document.body.classList.add('desktop-app');
 // Configuration backup is per device on the desktop (应用设置 → 当前设备配置).
 const backup=document.getElementById('exportConfig');
 if(backup){const box=backup.closest('details');box.hidden=true;}
 const install=document.getElementById('installApk');
 if(install)install.textContent='从本地安装包升级';
 const update=document.getElementById('checkUpdate');
 if(update)update.closest('details').querySelector('summary').textContent='软件更新（结果以弹窗显示）';
 const empty=document.querySelector('#empty p');
 if(empty)empty.textContent='切换到设备标签页，在「电机」里添加电机或 IMU。';
})();
