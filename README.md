# linSearch
linSearch is a python app for `find`, a GNU coreutil. this app allows you to search your files and folders on your linux PC.

# how to use
there are two ways you can use this python app:
- use the python script.
- use the program.

## using the python script
simply double-click the `linSearch.sh` file. if that doesn't work, you have to right-click the script --> click "properties" --> click the "Permissions" tab --> and then click "allow executing file as program."

alternatively, you can just open your terminal and run this command: `chmod +x linSearch.sh`

when you launch the script, the script will create the `venv` environment and install the necessary pip packages.

## using the executable
the steps are similar on using the script, although `venv` environment and this script's packages won't be installed since it's an executable.

### note
it's recommended to use the executable if you want the app filesize to be smaller. otherwise, use the script to receive the latest updates

# compiling
if you want to compile this script into exe, you can use [pyinstaller](https://pypi.org/project/pyinstaller/) or [nuitka](https://pypi.org/project/Nuitka/).<br>
for nuitka, use this command:
```bash
python -m nuitka  --mode=standalone --enable-plugin=pyside6  --include-module=askpass --include-module=indexer_service --include-data-files=components/components-for-compiled/dialog=dialog --output-filename=linSearch components/linSearch.py
```
note: make sure you enter `venv` first and install nuitka. you can do that by going to the root directory of the project and run `source venv/bin/activate` and then install nuitka (if you haven't) by running `pip install Nuitka`.

2nd note: make sure you execute the command at the root of this project folder (or just change the paths in the command to their correct paths)

# screenshot
<img src="https://raw.githubusercontent.com/eightynine77/linSearch/refs/heads/main/images/image.png" width="553" height="439">