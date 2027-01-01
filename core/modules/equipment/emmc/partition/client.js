    async function expand(){
      if(busy||!checked?.can_expand||!checked.plan?.plan_id)return;
      if(!await confirmAction((expansionMode==="maximum"?label("Максимальный режим использует предусмотренный системой резерв.\n","Maximum mode uses the system reserve.\n"):"")+label("Подтверждаю, что есть полная резервная копия eMMC на другом носителе. Расширить накопитель? Не выключайте принтер во время операции.","I have a complete eMMC backup on another device. Expand the storage? Do not power off the printer during the operation.")))return;
      const planId=checked.plan.plan_id;
      busy=true;stage="expand";checked=null;render();
      const task=typeof x4StartProgress==="function"?x4StartProgress():null;
      try{
        const answer=await request("emmc-expand",{confirm:true,backup_confirmed:true,plan_id:planId,mode:expansionMode});
        if(answer.status!=="complete"){
          warning(label("Расширение не подтверждено. Повторите проверку состояния; не запускайте операцию вслепую. Копия таблицы: ","Expansion not verified. Check status again; do not retry blindly. Table backup: ")+(answer.backup||"—"));
        }else{
          if(typeof refreshSystem==="function")refreshSystem();
        }
      }catch{warning(label("Результат не подтверждён. Повторите проверку состояния.","Result not verified. Check status again."));}
      finally{task?.finish();busy=false;render();}
    }

    function renderPartition(){
          const status={
            unconfirmed:label("Физический накопитель или таблица разделов не подтверждены.","Physical device or partition layout not verified."),
            partition_table_check_required:label("Есть свободная область рядом с разделом. Требуется проверка таблицы разделов перед расширением.","There is adjacent space. The partition table must be verified before expansion."),
            no_adjacent_space:label("Нет свободной области после раздела.","No free space immediately after the partition."),
            unsupported_or_readonly:label("Неподдерживаемая файловая система или режим только чтения.","Unsupported filesystem or read-only mode.")
          }[checked.expansion_status];
          const items=[[label("Физический объём","Physical capacity"),formatStorageBytes(checked.physical_bytes)],
            [label("Объём раздела","Partition size"),formatStorageBytes(checked.partition_bytes)],
            [label("Объём файловой системы","Filesystem capacity"),formatStorageBytes(checked.filesystem_bytes)],
            [label("Свободная область после раздела","Adjacent raw space"),formatUnallocatedBytes(checked.adjacent_bytes)]];
          items.push([label("Таблица разделов","Partition table"),checked.table_label||"—"],
            [label("Оставляемый резерв","Reserved space"),formatUnallocatedBytes(checked.reserve_bytes)],
            [label("Планируемое увеличение","Planned growth"),formatUnallocatedBytes(checked.planned_growth_bytes)],
            [label("Утилита разметки","Partition tool"),checked.partition_tool||"—"],
            [label("Утилита файловой системы","Filesystem tool"),checked.filesystem_tool||"—"]);
          items.forEach(([name,value])=>panel.append(el("p",name+": "+value,"emmc-result")));
          if(status&&!["verified_plan","nothing_to_expand"].includes(checked.plan_status))panel.append(el("p",status,"emmc-result"));
          const planStatus={
            verified_plan:checked.can_expand?label("Расширение доступно после подтверждения резервной копии.","Expansion is available after confirming a backup."):label("План проверен. Разрешение на выполнение отсутствует.","Plan verified. Execution permission unavailable."),
            nothing_to_expand:checked.mode==="recommended"&&checked.reserve_bytes>0?label("Раздел уже занимает рекомендуемый объём. Системный резерв сохранён.","The partition already uses the recommended size. The system reserve is retained."):label("Расширение не требуется.","No expansion needed."),
            maintenance_unavailable:label("Разрешение на проверку таблицы разделов не настроено.","Partition-table inspection permission is not configured."),
            printer_or_os_unknown:label("Подтвердите модель принтера и поддерживаемый Debian.","Confirm the printer model and supported Debian."),
            missing_growpart:label("Для безопасного расширения установите пакет cloud-guest-utils (growpart). Запись через sfdisk на смонтированном корневом разделе не разрешена.","Install cloud-guest-utils (growpart) for safe expansion. Direct sfdisk writes to the mounted root partition are not allowed."),
            reserve_unknown:label("Правило резерва не подтверждено.","Reserve policy not verified."),
            method_requires_validation:label("Утилиты найдены. Способ изменения раздела требует проверки на принтере.","Tools found. Partition growth method requires device validation."),
            missing_resize2fs:label("Утилита resize2fs отсутствует.","resize2fs is not installed."),
            unsupported_or_unconfirmed:label("Безопасность расширения не подтверждена.","Expansion safety not verified.")
          }[checked.plan_status]||label("Проверка таблицы разделов не пройдена. Расширение заблокировано.","Partition-table verification did not pass. Expansion is blocked.");
          if(checked.plan){
            panel.append(el("p",label("Текущий объём ФС","Current filesystem size")+": "+formatStorageBytes(checked.plan.actual_filesystem_bytes),"emmc-result"));
            panel.append(el("p",label("Планируемый объём раздела","Planned partition size")+": "+formatStorageBytes(checked.plan.target_partition_bytes),"emmc-result"));
          }
          panel.append(el("p",planStatus,"emmc-result"));

    }
