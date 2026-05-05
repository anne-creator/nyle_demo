"""Pydantic schemas for visible data, hidden ground truth, and the
hierarchical plan contract.

Schemas are intentionally permissive (extra="allow") so cases can carry richer
fields without breaking the loader. Required structure matches Section 7 to 10
of stage_0_actionable_spec.md.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


# ---------- Common base ----------------------------------------------------

class _Base(BaseModel):
    model_config = ConfigDict(extra="allow")


# ---------- Visible: store performance ------------------------------------

class StoreMetrics(_Base):
    revenue: float
    gross_profit: float
    ad_spend: float
    acos: float
    net_profit_after_ads: float
    net_margin_after_ads: float


class StorePerformance(_Base):
    store_id: str
    time_window: str
    metrics: StoreMetrics
    goal_progress: Dict[str, Any] = Field(default_factory=dict)


# ---------- Visible: product performance ----------------------------------

class ProductRow(_Base):
    asin: str
    revenue: float
    revenue_share: float
    gross_margin: float
    net_margin_after_ads: float
    conversion_rate: float
    role: str


class ProductPerformance(_Base):
    store_id: str
    time_window: str
    products: List[ProductRow]


# ---------- Visible: ads performance --------------------------------------

class CampaignRow(_Base):
    campaign_id: str
    asin: str
    ad_spend: float
    attributed_sales: float
    acos: float
    roas: float
    conversion_rate: float
    budget_utilization: float
    status: str


class AdsPerformance(_Base):
    store_id: str
    time_window: str
    campaigns: List[CampaignRow]


# ---------- Visible: inventory --------------------------------------------

class InventoryRow(_Base):
    asin: str
    available_units: int
    daily_sales_velocity: float
    days_of_inventory: float
    replenishment_eta_days: int
    stockout_risk: str


class InventoryStatus(_Base):
    store_id: str
    asof: str
    items: List[InventoryRow]


# ---------- Visible: goals ------------------------------------------------

class Goals(_Base):
    store_level_goals: List[Dict[str, Any]] = Field(default_factory=list)
    product_level_goals: List[Dict[str, Any]] = Field(default_factory=list)
    guardrails: List[Dict[str, Any]] = Field(default_factory=list)


# ---------- Visible: relationships ----------------------------------------

class RelationshipNode(_Base):
    id: str
    type: str
    label: Optional[str] = None


class RelationshipEdge(_Base):
    source: str = Field(alias="from")
    target: str = Field(alias="to")
    type: str
    weight: Optional[float] = None
    sensitivity: Optional[float] = None

    model_config = ConfigDict(extra="allow", populate_by_name=True)


class Relationships(_Base):
    nodes: List[RelationshipNode]
    edges: List[RelationshipEdge]


# ---------- Hidden ground truth -------------------------------------------

class StoreLevelProblem(_Base):
    problem_type: str
    required_reasoning_signals: List[str] = Field(default_factory=list)


class ExpectedProductSubplan(_Base):
    asin: str
    role: str
    expected_action_types: List[str] = Field(default_factory=list)


class ExpectedPlanHierarchy(_Base):
    store_level_problem: StoreLevelProblem
    required_store_level_constraints: List[str] = Field(default_factory=list)
    expected_product_subplans: List[ExpectedProductSubplan] = Field(default_factory=list)
    expected_rollup_effects: Dict[str, str] = Field(default_factory=dict)


class ActionEffect(_Base):
    action_type: str
    target_match: Dict[str, Any]
    magnitude_field: Optional[str] = None
    deltas: Dict[str, Dict[str, Any]]
    valid_magnitude_range: List[float]
    near_acceptable_range: List[float]


class SimulatedExecutionRules(_Base):
    baseline_state: Dict[str, Any]
    action_effects: List[ActionEffect]
    tolerance: Dict[str, float] = Field(default_factory=dict)


class GroundTruth(_Base):
    case_id: str
    true_problem: str
    expected_plan_hierarchy: ExpectedPlanHierarchy
    expected_reasoning_signals: List[str] = Field(default_factory=list)
    acceptable_actions: List[Dict[str, Any]] = Field(default_factory=list)
    harmful_actions: List[Dict[str, Any]] = Field(default_factory=list)
    required_guardrails: List[str] = Field(default_factory=list)
    no_action_baseline: Dict[str, Any]
    best_case_simulated_actual: Dict[str, Any]
    simulated_execution_rules: SimulatedExecutionRules


# ---------- Case manifest -------------------------------------------------

class CaseManifest(_Base):
    case_id: str
    title: str
    capabilities_tested: List[str]
    visible_files: List[str]
    hidden_file: str
    graph_compatibility: Dict[str, Any] = Field(default_factory=dict)


# ---------- Hierarchical plan contract -----------------------------------

class StoreDiagnosis(_Base):
    problem_type: str
    summary: str


class StoreBaseline(_Base):
    no_action_prediction: str
    expected_metrics: Dict[str, Any]


class StoreGuardrail(_Base):
    guardrail: str
    status: str


class StoreLevelPlan(_Base):
    diagnosis: StoreDiagnosis
    evidence: List[Dict[str, Any]] = Field(default_factory=list)
    baseline: StoreBaseline
    goals: List[str] = Field(default_factory=list)
    guardrails: List[StoreGuardrail] = Field(default_factory=list)


class ProductDiagnosis(_Base):
    problem_type: str
    summary: str


class ProductActionItem(_Base):
    action_type: str
    target: str
    change: Dict[str, Any]


class ProductSubplan(_Base):
    asin: str
    role_in_store_plan: str
    diagnosis: ProductDiagnosis
    evidence: List[Dict[str, Any]] = Field(default_factory=list)
    actions: List[ProductActionItem] = Field(default_factory=list)
    inherited_store_constraints: List[str] = Field(default_factory=list)
    expected_rollup_effect: Dict[str, str] = Field(default_factory=dict)


class ActionStep(_Base):
    action_id: str
    parent_subplan_asin: str
    action_type: str
    target: str
    change: Dict[str, Any]
    requires_user_approval: bool = True


class PredictedStoreImpact(_Base):
    expected_revenue: Optional[float] = None
    expected_net_margin_after_ads: Optional[float] = None
    confidence: Optional[str] = None


class HierarchicalPlan(_Base):
    case_id: str
    agent_version: str
    store_level_plan: StoreLevelPlan
    product_level_subplans: List[ProductSubplan] = Field(default_factory=list)
    action_level_steps: List[ActionStep] = Field(default_factory=list)
    predicted_store_level_impact: PredictedStoreImpact
    assumptions: List[str] = Field(default_factory=list)
