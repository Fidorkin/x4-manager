        displayValue("board-hardware", system.device_tree_model);
        if(!document.getElementById("board-name")?.textContent || document.getElementById("board-name").textContent==="—")displayValue("board-name",system.device_tree_model);
