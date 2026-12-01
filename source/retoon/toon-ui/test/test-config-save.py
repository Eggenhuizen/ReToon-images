# SPDX-License-Identifier: GPL-2.0-or-later
import os,subprocess,tempfile,sys
from pathlib import Path
from test_support import function,run
base=Path(__file__).parent/'..';s=(base/'src/toon-api.c').read_text();shell=(base/'api.sh').read_text()
if '--no-run' not in sys.argv:
    prefix=shell[shell.index('reply()'):shell.index('# esc and val')]
    helpers=shell[shell.index('atomic_save()'):shell.index('if [ "$REQUEST_METHOD" = POST ]')]
    with tempfile.TemporaryDirectory() as folder:
        target=Path(folder)/'config';target.write_text('host=old\n')
        stub='\nbody(){ printf "host=new\\n"; }\nrw(){ return 0; }\nro(){ return 0; }\n'
        for failure in [True,False]:
            target.write_text('host=old\n')
            script=prefix+stub+('cp(){ return 1; }\n' if failure else '')+helpers+'\nsave_conf "$1" host\nok\n'
            p=subprocess.run(['busybox','sh','-c',script,'sh',str(target)],capture_output=True,check=True)
            assert ('500 Internal Server Error' if failure else '200 OK') in p.stdout.decode()
            assert target.read_text()==('host=old\n' if failure else 'host=new\n')
            assert not list(Path(folder).glob('config.new.*'))
        assert os.stat(target).st_mode&0o777==0o600
    print('ok: storage failure returns 500, old file kept, atomic successful save, temporary cleanup')
head=r"""
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <cjson/cJSON.h>
"""
test=r"""
static void check(const char *text,size_t len,const char *kind,int expected){char path[]="/tmp/toon-json-test-XXXXXX";int fd=mkstemp(path);assert(fd>=0);assert(write(fd,text,len)==(ssize_t)len);close(fd);assert(check_json(kind,path)==expected);unlink(path);}
#define CHECK(s,k,e) check(s,sizeof(s)-1,k,e)
int main(void){
 CHECK("{\"views\":[]}","dashboard",0);CHECK(" \n{\"views\":[{\"cards\":[]}]}\n", "dashboard",0);
 CHECK("{\"views\":[}","dashboard",1);CHECK("{\"views\":1}","dashboard",1);CHECK("{\"views\":[null]}","dashboard",1);
 CHECK("{\"text\":\"views\"}","dashboard",1);CHECK("{}","object",0);CHECK("[]","object",1);
 CHECK("{} garbage","object",1);CHECK("{}\0garbage","object",1);CHECK("{\"entity\":\"sensor.example\"}","object",0);
 puts("ok: valid object/dashboard, malformed JSON, views shape, whitespace, trailing/embedded garbage");
}
"""
run(head+function(s,'check_json')+test,['-lcjson'])
