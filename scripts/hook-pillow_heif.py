from PyInstaller.utils.hooks import collect_data_files, collect_delvewheel_libs_directory, copy_metadata

datas = collect_data_files("pillow_heif") + copy_metadata("pillow-heif")
datas, binaries = collect_delvewheel_libs_directory("pillow_heif", datas=datas)
hiddenimports = ["_pillow_heif"]
