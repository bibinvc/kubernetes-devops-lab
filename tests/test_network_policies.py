"""Static checks for the lab's intended least-privilege traffic model."""

import importlib.util
import unittest
from pathlib import Path


spec = importlib.util.spec_from_file_location("render", Path(__file__).parents[1] / "scripts/render.py")
render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render)


def policy_specs(include_waf=True):
    resources = render.resources(
        "bvc-platform", "bvc-ops:1.0.0", "postgres:17-bookworm",
        "owasp/modsecurity-crs:nginx", include_waf=include_waf,
    )
    return {
        item["metadata"]["name"]: item["spec"]
        for item in resources
        if item["kind"] == "NetworkPolicy"
    }


class NetworkPolicyChecks(unittest.TestCase):
    def setUp(self):
        self.policies = policy_specs()

    def test_lab_client_has_only_the_explicit_waf_egress_exception(self):
        self.assertIn("lab-client-to-waf", self.policies)
        policy = self.policies["lab-client-to-waf"]
        self.assertEqual(policy["podSelector"], {"matchLabels": {"app": "untrusted-probe"}})
        self.assertEqual(policy["policyTypes"], ["Egress"])
        self.assertEqual(
            policy["egress"],
            [{"to": [{"podSelector": {"matchLabels": {"app": "waf"}}}],
              "ports": [{"protocol": "TCP", "port": 8080}]}],
        )

    def test_no_other_egress_exception_selects_the_lab_client(self):
        selected = set()
        labels = {"app": "untrusted-probe"}
        for name, policy in self.policies.items():
            if "Egress" not in policy["policyTypes"]:
                continue
            selector = policy["podSelector"]
            if selector.get("matchExpressions"):
                self.fail(f"Review the new expression selector in {name}")
            matches = selector.get("matchLabels", {})
            if all(labels.get(key) == value for key, value in matches.items()):
                selected.add(name)
        self.assertEqual(selected, {"default-deny", "allow-dns", "lab-client-to-waf"})

    def test_app_and_database_ingress_keep_their_specific_sources(self):
        self.assertEqual(
            self.policies["app-from-waf"]["ingress"],
            [{"from": [{"podSelector": {"matchLabels": {"app": "waf"}}}],
              "ports": [{"port": 8080}]}],
        )
        self.assertEqual(
            self.policies["database-from-app"]["ingress"],
            [{"from": [{"podSelector": {"matchLabels": {"app": "ops-app"}}}],
              "ports": [{"port": 5432}]}],
        )

    def test_legacy_manifests_do_not_create_waf_egress_exception(self):
        self.assertNotIn("lab-client-to-waf", policy_specs(include_waf=False))


if __name__ == "__main__":
    unittest.main()
