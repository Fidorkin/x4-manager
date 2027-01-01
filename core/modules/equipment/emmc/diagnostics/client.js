    function renderDiagnostics(){
          const unknown=label("Нет данных","Unavailable"),notChecked=label("Не проверено","Not checked");
          const wear=String(checked.wear_raw||"").trim().split(/\s+/);
          const decodeWear=value=>{
            if(!/^0x[0-9a-f]{2}$/i.test(value||""))return unknown;
            const n=parseInt(value,16);
            return n>=1&&n<=10?String((n-1)*10)+"–"+String(n*10)+" %":n===11?label("Ресурс превышен","Lifetime exceeded"):unknown;
          };
          const reserveCode=String(checked.pre_eol_raw||"").trim().toLowerCase();
          const reserve={"0x01":label("Норма","Normal"),"0x02":label("Предупреждение","Warning"),"0x03":label("Критическое состояние","Critical")} [reserveCode]||unknown;
          const countStatus=(count,zero)=>!Number.isSafeInteger(count)||count<0?unknown:count===0?zero:String(count);
          const items=[
            [label("Производитель (ID)","Manufacturer ID"),checked.manufacturer_id||unknown],
            [label("Модель","Model"),checked.model||unknown],
            [label("Устройство","Device"),checked.device||unknown],
            [label("Раздел","Partition"),checked.partition||unknown],
            [label("Физический объём","Physical capacity"),formatStorageBytes(checked.physical_bytes)],
            [label("Объём раздела","Partition size"),formatStorageBytes(checked.partition_bytes)],
            [label("Файловая система","Filesystem"),checked.filesystem||unknown],
            [label("Состояние раздела","Partition health"),checked.partition_table_verified?label("Таблица разделов подтверждена; ФС не проверена","Partition table verified; filesystem not checked"):notChecked],
            [label("Износ памяти (A / B)","Memory wear (A / B)"),decodeWear(wear[0])+" / "+decodeWear(wear[1])],
            [label("Резервные блоки (pre-EOL)","Spare blocks (pre-EOL)"),reserve],
            [label("Ошибки файловой системы ext4","ext4 filesystem errors"),countStatus(checked.health?.filesystem_errors,label("0 · Не зарегистрированы","0 · None recorded"))],
            [label("Ошибки eMMC в доступном журнале ядра","eMMC errors in available kernel log"),countStatus(checked.health?.kernel_error_events,label("Не обнаружены","None detected"))],
            [label("Режим записи","Access mode"),checked.read_only===true?label("Только чтение","Read-only"):checked.read_only===false?label("Чтение и запись","Read-write"):unknown]
          ];
          items.forEach(([name,value])=>panel.append(el("p",name+": "+value,"emmc-result")));
    }
