  const repairCommand="(\nset -eu\ngrep -Eq '^VERSION_ID=\"?10\"?$' /etc/os-release\ntest \"$(findmnt -n -o SOURCE -T /var/log)\" = /dev/zram1\ntest \"$(systemctl show -p User --value xrdp)\" = xrdp\ntest \"$(systemctl show -p Group --value xrdp)\" = xrdp\ntest ! -e /var/log/xrdp.log && test ! -L /var/log/xrdp.log || { echo 'XRDP log exists; check journalctl -u xrdp.' >&2; exit 1; }\nif systemctl is-active --quiet xrdp; then exit 1; fi\nsudo install -d /etc/systemd/system/xrdp.service.d\nsudo sh -c 'set -C; umask 022; cat > /etc/systemd/system/xrdp.service.d/20-xrdp-log.conf' <<'X4XRDP'\n[Unit]\nAfter=armbian-zram-config.service armbian-ramlog.service\nRequiresMountsFor=/var/log\n\n[Service]\nExecStartPre=+/bin/sh -c 'echo \"f /var/log/xrdp.log 0640 xrdp xrdp - -\" | /usr/bin/systemd-tmpfiles --create -'\nX4XRDP\nsudo systemctl daemon-reload\nsudo systemctl restart xrdp\nsleep 3\nsystemctl is-active xrdp\nss -H -ltn '( sport = :3389 )' | grep LISTEN\n)";
        if(id==="system-rdp" && selected.action==="repair-xrdp-log"){
          const field=passwordField();
          const repair=make("button",locale.rdp0);
          const result=make("pre","");
          result.setAttribute("role","status");
          repair.onclick=async()=>{
            if(busy || !field.value)return;
            const password=field.value;
            field.value="";
            busy=true;
            repair.disabled=true;
            result.textContent=locale.rdp1;
            try{
              const data=await maintenance("repair-rdp",password);
              result.textContent=(data.ok?locale.rdp2:locale.rdp3)+"\n"+data.output;
            }catch(error){
              result.textContent=maintenanceError(error);
            }finally{
              busy=false;
              repair.disabled=false;
            }
          };
          section.append(field,repair,result);
          const manual=make("details","");
          manual.append(make("summary",locale.rdp4));
          const command=make("textarea",repairCommand);
          command.readOnly=true;
          command.rows=6;
          command.style.width="100%";
          command.setAttribute("aria-label",locale.rdp5);
          const copy=make("button",locale.rdp6);
          copy.onclick=()=>{
            command.select();
            if(document.execCommand("copy"))copy.textContent=locale.rdp7;
          };
          manual.append(command,copy);
          section.append(manual);
        }
