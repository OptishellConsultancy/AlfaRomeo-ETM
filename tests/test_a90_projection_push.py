import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class ProjectionPushTests(unittest.TestCase):
    def test_push(self):
        source = r"""
#include <assert.h>
#include "a90_projection_push.h"
#include "a90_projection_push_receiver.h"
#include "a90_projection_desktop_owner.c"
static int ends;
static unsigned surface_height=480;
int ilm_getScreenResolution(uint32_t id,uint32_t *width,uint32_t *height) {
    assert(id==0);
    *width=1280; *height=480;
    return 0;
}
int ilm_getPropertiesOfSurface(uint32_t id,SurfaceProperties *surface) {
    assert(id==30);
    *surface=(SurfaceProperties){0};
    surface->rectangles.original_size[0]=1280;
    surface->rectangles.original_size[1]=surface_height;
    return 0;
}
A90IlmResult a90_ilm_observe(A90IlmSession *s,uint64_t g,uint64_t q,const A90GeometryInput *input) {
    assert(s->generation==g && s->selection==q);
    return input->uncropped ? A90_ILM_WIDE : A90_ILM_FACTORY;
}
A90IlmResult a90_ilm_begin(A90IlmSession *s,uint64_t g) {
    s->generation=g; s->active=1; s->selection=0; return A90_ILM_FACTORY;
}
A90IlmResult a90_ilm_acknowledge(A90IlmSession *s,uint64_t g,
                                uint64_t q,uint32_t p) {
    assert(s->generation==g);
    s->selection=q; s->profile=p;
    return A90_ILM_FACTORY;
}
A90IlmResult a90_ilm_end(A90IlmSession *s,uint64_t g) {
    assert(s->generation==g);
    s->active=0; s->profile=0; s->wide=0;
    if (++ends==1) return A90_ILM_ROLLBACK_PENDING;
    return A90_ILM_FACTORY;
}
int main(void) {
    int fd[2];
    assert(socketpair(AF_UNIX,SOCK_SEQPACKET,0,fd)==0);
    A90ProjectionDesktop d={.fd=-1};
    A90ProjectionPush p={.fd=fd[1],.pid=getpid(),.uid=getuid()};
    A90IlmResult r;
    assert(a90_desktop_open(&d,fd[0],getpid(),getuid(),1)==A90_ILM_FACTORY);
    for (uint32_t id=1;id<=2;id++) {
        assert(a90_push_select(&p,id,2));
        assert(a90_push_complete(&p,id,2,1));
        assert(a90_push_receiver_step(&d,100,20,&r)==1);
        assert(d.events.session.selection==id*2-1);
        assert(d.events.session.profile==0);
        assert(a90_push_receiver_step(&d,101,20,&r)==1);
        assert(d.events.session.selection==id*2);
        assert(d.events.session.profile==2);
    }
    assert(a90_push_select(&p,3,2));
    assert(a90_push_receiver_step(&d,200,20,&r)==1);
    assert(a90_push_receiver_step(&d,220,20,&r)==-1);
    assert(r==A90_ILM_ROLLBACK_PENDING && ends==1);
    assert(a90_desktop_close(&d)==A90_ILM_FACTORY);
    a90_push_revoke(&p);
    /* A restarted producer begins at worker ID 1 on a new connection. */
    assert(socketpair(AF_UNIX,SOCK_SEQPACKET,0,fd)==0);
    p=(A90ProjectionPush){.fd=fd[1],.pid=getpid(),.uid=getuid()};
    assert(a90_desktop_open(&d,fd[0],getpid(),getuid(),1)==A90_ILM_REJECTED);
    assert(a90_desktop_open(&d,fd[0],getpid(),getuid(),2)==A90_ILM_FACTORY);
    assert(a90_push_select(&p,1,1));
    assert(a90_push_complete(&p,1,1,1));
    assert(a90_push_receiver_step(&d,300,20,&r)==1);
    assert(a90_push_receiver_step(&d,301,20,&r)==1);
    assert(d.events.session.selection==2 && d.events.session.profile==1);
    assert(a90_desktop_close(&d)==A90_ILM_FACTORY);
    a90_push_revoke(&p);
    ends=0;
    assert(a90_owner_dispatch(400,20,&r)==0 && r==A90_ILM_FACTORY);
    assert(ends==0);
    assert(socketpair(AF_UNIX,SOCK_SEQPACKET,0,fd)==0);
    p=(A90ProjectionPush){.fd=fd[1],.pid=getpid(),.uid=getuid()};
    assert(a90_owner_surface_open(fd[0],getpid(),getuid(),1)==A90_ILM_FACTORY);
    assert(a90_push_select(&p,1,2));
    assert(a90_owner_dispatch(401,20,&r)==1);
    assert(a90_owner_dispatch(421,20,&r)==-1);
    assert(r==A90_ILM_ROLLBACK_PENDING && ends==1);
    assert(a90_owner_poll_fd()==-1);
    assert(a90_owner_dispatch(422,20,&r)==0 && r==A90_ILM_FACTORY);
    assert(ends==2);
    assert(a90_owner_dispatch(423,20,&r)==0 && ends==2);
    a90_push_revoke(&p);

    assert(socketpair(AF_UNIX,SOCK_SEQPACKET,0,fd)==0);
    p=(A90ProjectionPush){.fd=fd[1],.pid=getpid(),.uid=getuid()};
    assert(a90_owner_surface_open(fd[0],getpid(),getuid(),2)==A90_ILM_FACTORY);
    static uint8_t pixels[1280*720];
    pixels[120*1280]=pixels[599*1280]=1;
    A90GeometryInput input={2,1280,480,30,300,1280,720,1};
    assert(a90_push_select(&p,1,2));
    assert(a90_owner_dispatch(500,20,&r)==1);
    assert(a90_owner_observe_frame(2,1,&input,pixels,sizeof pixels,1280,1)==A90_ILM_REJECTED);
    assert(a90_push_complete(&p,1,2,1));
    assert(a90_owner_dispatch(501,20,&r)==1);
    uint64_t selection=a90_owner_selection_token();
    assert(a90_owner_observe_frame(1,selection,&input,pixels,sizeof pixels,1280,1)==A90_ILM_REJECTED);
    assert(a90_owner_observe_frame(2,selection,&input,NULL,0,1280,1)==A90_ILM_FACTORY);
    assert(a90_owner_observe_frame(2,selection,&input,pixels,sizeof pixels,1280,1)==A90_ILM_WIDE);
    uint8_t packet[A90_SELECTION_SIZE];
    assert(a90_selection_encode(packet,sizeof packet,1,2));
    packet[2]='F';
    assert(send(fd[1],packet,sizeof packet,0)==sizeof packet);
    assert(a90_owner_dispatch(502,20,&r)==1 && owner.decoded_selection==selection);
    surface_height=720;
    assert(a90_owner_dispatch(503,20,&r)==1 && r==A90_ILM_WIDE);
    assert(!owner.decoded_selection);
    assert(a90_push_select(&p,2,2));
    assert(a90_push_complete(&p,2,2,1));
    assert(a90_owner_dispatch(504,20,&r)==1);
    assert(a90_owner_dispatch(505,20,&r)==1);
    assert(send(fd[1],packet,sizeof packet,0)==sizeof packet);
    assert(a90_owner_dispatch(506,20,&r)==1 && !owner.decoded_selection);
    assert(a90_owner_surface_close(2)==A90_ILM_FACTORY);
    assert(a90_owner_observe_frame(2,selection,&input,pixels,sizeof pixels,1280,1)==A90_ILM_REJECTED);
    a90_push_revoke(&p);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / "test.c"
            exe = pathlib.Path(tmp) / "test"
            src.write_text(source)
            subprocess.run(["gcc", "-D_GNU_SOURCE", "-std=c11", "-Wall",
                            "-Wextra", "-Werror", "-I",
                            str(ROOT / "tools/native"), str(src),
                            str(ROOT / "tools/native/a90_frame_margin.c"),
                            "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=10)
