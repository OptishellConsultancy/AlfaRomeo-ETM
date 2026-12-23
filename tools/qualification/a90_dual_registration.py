"""A90 ARM dual-profile registration hook for offline qualification."""
from tools.patching.build_adaptive_aap import (
    PROFILE, branch, hooks, word_bytes,
)


def registration(start, control):
    """Offer donor wide first, then replay the entire original small call.

    A90 uses four stack arguments, unlike B66's five. Keep A90's original
    frame-rate and final two stack arguments; only wide enum/margins/density
    differ. Neither the cached resolution member nor original caller stack
    is modified.
    """
    detector = start + 0x80
    words = [
        0xe92d401f,                      # push {r0-r4,lr}
        0xe3510001,                      # cmp r1,#1
        0,                               # bne restore
        branch(start+12, detector, True),
        0xe3500001,                      # cmp r0,#1
        0,                               # bne restore
        0xe3a00006,                      # mov r0,#6 (check desktop readiness)
        branch(start+28, control, True),
        0xe3500001,                      # cmp r0,#1
        0,                               # bne restore
        0xe24dd010,                      # sub sp,sp,#16
        0xe59d0010,                      # ldr r0,[sp,#16] (sink)
        0xe3a01002,                      # mov r1,#2
        0xe59d2018,                      # ldr r2,[sp,#24] (stock fps)
        0xe3a03000,                      # mov r3,#0 (horizontal margin)
        0xe3a0c0f0, 0xe58dc000,          # vertical margin 240
        0xe3a0c0ae, 0xe58dc004,          # density 174
        0xe59dc030, 0xe58dc008,          # copy stock original sp+8
        0xe59dc034, 0xe58dc00c,          # copy stock original sp+12
        branch(start+92, PROFILE, True),
        0xe28dd010,                      # add sp,sp,#16
    ]
    restore = start + 4*len(words)
    for index in (2, 5, 9):
        words[index] = branch(start+4*index, restore, condition=1)
    words.extend([0xe8bd401f, branch(restore+4, PROFILE)])
    code = word_bytes(words)
    assert len(code) <= 0x80
    # Reuse only the previously examined framebuffer detector, never the
    # historical single-profile/member or decoder override hooks.
    return code.ljust(0x80, b'\0') + hooks(start)[0][0x80:]
