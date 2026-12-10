import unittest
from guest_direct_calls import transform

class DirectCallTests(unittest.TestCase):
    def test_requires_same_unit_and_proven_and_hot(self):
        src="""DEFINE_REX_FUNC(sub_82000001) {
    sub_82000002(ctx, base);
    sub_82000003(ctx, base);
    sub_82000004(ctx, base);
    sub_82000001(ctx, base);
    REX_CALL_INDIRECT_FUNC(ctr);
}
DEFINE_REX_FUNC(sub_82000002) {
    sub_82000003(ctx, base);
}
DEFINE_REX_FUNC(sub_82000003) {
}
"""
        out,counts=transform(src,{"sub_82000002","sub_82000004"},{"sub_82000001"})
        self.assertEqual(counts,{"sub_82000002":1})
        self.assertIn("__imp__sub_82000002(ctx, base);",out)
        self.assertIn("sub_82000003(ctx, base);",out)
        self.assertIn("sub_82000004(ctx, base);",out)
        self.assertIn("sub_82000001(ctx, base);",out)
        self.assertIn("REX_CALL_INDIRECT_FUNC(ctr);",out)
        self.assertEqual(transform(out,{"sub_82000002"},{"sub_82000001"})[0],out)

    def test_cold_function_unchanged(self):
        src="DEFINE_REX_FUNC(sub_82000001) {\n\tsub_82000002(ctx, base);\n}\nDEFINE_REX_FUNC(sub_82000002) {\n}\n"
        self.assertEqual(transform(src,{"sub_82000002"},set()),(src,{}))
