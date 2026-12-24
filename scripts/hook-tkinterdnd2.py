from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata


datas = collect_data_files("tkinterdnd2", includes=["tkdnd/win-x64/*.tcl"])
datas += copy_metadata("tkinterdnd2")
binaries = [(source, destination) for source, destination in collect_dynamic_libs("tkinterdnd2")
            if destination.replace("\\", "/").endswith("/win-x64")]
