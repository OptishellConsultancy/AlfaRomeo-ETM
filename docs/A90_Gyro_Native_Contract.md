# A90 native gyro contract

Factory hmi_mycar SHA256: 3aa246dd6a28dc07ad01d560a3c93f9e54a1f1f2f598548e87eb7ac01c175675.

Static evidence from ELF symbols, initialized sections and ARM disassembly:
- CGyro_Data vtable 0x5ea70, address point 0x5ea78.
- Literal at 0x4335c contains 0x5ea78; constructor loads it at 0x42b1c and stores at parent +0xeec at 0x42b20.
- CPxyVehicle::init at 0x3eecc–0x3eedc registers parent +0xeec with function 0x0223.
- Vtable slot at 0x5ea90 contains decoder 0x4228c.
- Decoder accepts status operation 0x0c, delegates 0x0f to base, rejects other operations.
- Status decoding invalidates proxy before reading fields; sets valid only after all reads succeed.
- Native typed fields in order: bool lateral failure (+0x7c), uword lateral (+0x7e), bool longitudinal failure (+0x80), uword longitudinal (+0x82), bool yaw failure (+0x84), uword yaw (+0x86), ubyte slope (+0x88).
- All three uwords are bounded 0..4095; slope 0..255.

These are native object offsets, not wire offsets. Physical scaling, subscription ownership, runtime availability and transport framing remain unqualified. Do not display raw counts as physical units or enable new vehicle requests based on this evidence alone.
