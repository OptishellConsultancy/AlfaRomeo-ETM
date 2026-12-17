import json
import os
import tempfile
import unittest
from pathlib import Path

from tools.qualification.audit_a90_runtime import Module, digest, inspect, inventory, resolve, stage, HOOKS
from tools.qualification.check_a90_loader import verify_stage, validate_listing


def fake(path,soname=None,needed=(),interpreter=None,requires=(),versions=(),exports=(),imports=(),kind="ET_DYN"):
    path=Path(path)
    return Module(path,digest(path),soname,tuple(needed),interpreter,tuple(requires),
                  frozenset(versions),frozenset(exports),frozenset(imports),kind,())


class RuntimeAuditTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.loader=self.module("ld-linux-armhf.so.3",exports=("ld_internal",))
        self.lib=self.module("libc.so.6",versions=("GLIBC_2.4",),exports=("pthread_mutex_lock",))
        self.stream=self.module("libh264streaming.so.0.1",needed=("liba90_factory_bridge.so","libc.so.6"))
        self.bridge=self.module("liba90_factory_bridge.so",needed=("libc.so.6",),
                                exports=HOOKS,imports=("pthread_mutex_lock",),
                                requires=(("libc.so.6","GLIBC_2.4"),))
        self.aap=self.module("bcm_aap",soname=None,kind="ET_EXEC",interpreter="/lib/ld-linux-armhf.so.3",
                             needed=(self.stream.soname,self.bridge.soname),imports=("a90_aap_control",))
        self.index={self.loader.soname:[self.loader],self.lib.soname:[self.lib]}

    def module(self,name,**kwargs):
        path=self.root/name
        path.write_bytes(name.encode())
        kwargs.setdefault("soname",name)
        return fake(path,**kwargs)

    def resolve(self,index=None,**kw):
        return resolve(self.aap,self.stream,self.bridge,self.index if index is None else index,**kw)

    def test_complete_closure_and_verified_staging(self):
        report,selected=self.resolve()
        self.assertTrue(report["complete"])
        self.assertEqual(len(selected),4)
        dest=self.root/"stage"
        stage(dest,self.aap,selected,report)
        self.assertEqual(verify_stage(dest),json.loads((dest/"manifest.json").read_text()))
        (dest/"lib/libc.so.6").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            verify_stage(dest)

    def test_changed_source_refuses_staging(self):
        report,selected=self.resolve()
        self.lib.path.write_bytes(b"changed after audit")
        with self.assertRaises(ValueError):
            stage(self.root/"stage",self.aap,selected,report)
        self.assertFalse((self.root/"stage").exists())

    def test_missing_dependency_refuses_staging(self):
        report,selected=self.resolve({})
        self.assertEqual(report["missing"],["ld-linux-armhf.so.3","libc.so.6"])
        self.assertFalse(report["complete"])
        with self.assertRaises(ValueError):
            stage(self.root/"stage",self.aap,selected,report)
        self.assertFalse((self.root/"stage").exists())

    def test_duplicate_distinct_provider_refused(self):
        alternative=self.module("other-libc",soname="libc.so.6")
        self.index["libc.so.6"].append(alternative)
        report,_=self.resolve()
        self.assertFalse(report["complete"])
        self.assertIn("libc.so.6",report["conflicts"])
        report,_=self.resolve(overrides={"libc.so.6":self.lib})
        self.assertTrue(report["complete"])

    def test_identical_duplicate_provider_permitted(self):
        path=self.root/"copy"
        path.write_bytes(self.lib.path.read_bytes())
        copy=fake(path,soname=self.lib.soname,versions=self.lib.versions,exports=self.lib.exports)
        self.index["libc.so.6"].append(copy)
        self.assertTrue(self.resolve()[0]["complete"])

    def test_version_and_strong_symbol_errors(self):
        self.index["libc.so.6"]=[self.module("wrong-libc",soname="libc.so.6",versions=("GLIBC_2.3",))]
        report,_=self.resolve()
        self.assertFalse(report["complete"])
        self.assertEqual(report["version_errors"][0][1:],("libc.so.6","GLIBC_2.4"))
        self.assertIn((str(self.bridge.path),"pthread_mutex_lock"),report["unresolved_strong_names"])

    def test_hook_must_resolve_only_to_companion(self):
        self.index["libc.so.6"]=[self.module("duplicate",soname="libc.so.6",
                                            versions=("GLIBC_2.4",),exports=("pthread_mutex_lock","a90_aap_control"))]
        self.assertIn("a90_aap_control",self.resolve()[0]["hook_provider_errors"])

    def test_inventory_refuses_nonelf_and_symlink(self):
        bogus=self.root/"libinvalid.so"
        bogus.write_bytes(b"not an ELF")
        (self.root/"libexternal.so").symlink_to("/lib/libc.so.6")
        index,rejected=inventory([self.root])
        self.assertFalse(index)
        self.assertTrue(any(x["path"]==str(bogus) for x in rejected))
        self.assertFalse(any("libexternal.so" in x["path"] for x in rejected))

    def test_loader_listing_requires_exact_paths_and_all_modules(self):
        report,selected=self.resolve()
        root=self.root/"stage"
        listing="\n".join(f"{n} => {root/'lib'/n} (0x1234)" for n in selected)
        validate_listing(listing,root,selected)
        with self.assertRaises(ValueError):
            validate_listing(listing.replace(str(root)," /host"),root,selected)
        with self.assertRaises(ValueError):
            validate_listing(listing.replace("libc.so.6 =>","unknown =>"),root,selected)
        with self.assertRaises(ValueError):
            validate_listing("\n".join(x for x in listing.splitlines() if not x.startswith("libc.so.6")),root,selected)
        with self.assertRaises(ValueError):
            validate_listing("libc.so.6 => not found",root,selected)


@unittest.skipUnless(os.getenv("A90_TARGET_LIBS"),"exact native libraries required")
class OriginalLibraryTests(unittest.TestCase):
    def test_actual_sonames_and_version_requirements(self):
        root=Path(os.environ["A90_TARGET_LIBS"])
        index,_=inventory([root])
        self.assertTrue({"libgstreamer-1.0.so.0","libgobject-2.0.so.0","libgstvideo-1.0.so.0"} <= set(index))
        gst=index["libgstreamer-1.0.so.0"][0]
        self.assertIn("libc.so.6",gst.needed)
        self.assertIn(("libc.so.6","GLIBC_2.4"),gst.requires)
        self.assertIn("gst_util_get_timestamp",gst.exports)
