"""多供应商 LLM 模型目录与选择解析。

所有供应商都走 OpenAI 兼容的 /chat/completions 接口，因此可以用同一套
Agent / function calling 逻辑。模型目录只暴露必要元数据，绝不返回 API Key。
"""
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from ..config import Settings, settings


class ModelConfigError(ValueError):
    """模型不存在或尚未配置可用凭据。"""


@dataclass(frozen=True)
class ModelSpec:
    id: str
    provider: str
    provider_label: str
    model: str
    base_url: str
    api_key: str = field(repr=False)
    api_key_env: str
    missing_config: Tuple[str, ...] = ()
    supports_tools: bool = True

    @property
    def configured(self) -> bool:
        return not self.missing_config

    def public_dict(self, *, is_default: bool = False) -> dict:
        return {
            "id": self.id,
            "provider": self.provider,
            "provider_label": self.provider_label,
            "label": self.model,
            "model": self.model,
            "base_url": self.base_url,
            "api_key_env": self.api_key_env,
            "configured": self.configured,
            "missing_config": list(self.missing_config),
            "supports_tools": self.supports_tools,
            "is_default": is_default,
        }


def _split_models(value: str) -> List[str]:
    result: List[str] = []
    for item in (value or "").replace("\n", ",").replace(";", ",").split(","):
        model = item.strip()
        if model and model not in result:
            result.append(model)
    return result


def _make_group(
    provider: str,
    provider_label: str,
    models_text: str,
    base_url: str,
    api_key: str,
    api_key_env: str,
    *,
    missing_config: Tuple[str, ...] = (),
) -> List[ModelSpec]:
    models = _split_models(models_text)
    base = (base_url or "").strip().rstrip("/")
    specs: List[ModelSpec] = []
    for model in models:
        specs.append(
            ModelSpec(
                id=f"{provider}:{model}",
                provider=provider,
                provider_label=provider_label,
                model=model,
                base_url=base,
                api_key=api_key or "",
                api_key_env=api_key_env,
                missing_config=missing_config or (() if api_key else (api_key_env,)),
            )
        )
    return specs


class ModelCatalog:
    def __init__(self, cfg: Settings) -> None:
        self.cfg = cfg
        self.models: Tuple[ModelSpec, ...] = tuple(self._build_models(cfg))

    @staticmethod
    def _build_models(cfg: Settings) -> List[ModelSpec]:
        specs: List[ModelSpec] = []

        specs.extend(_make_group(
            "deepseek", "DeepSeek", cfg.deepseek_models,
            cfg.deepseek_base_url, cfg.deepseek_api_key, "DEEPSEEK_API_KEY",
        ))
        specs.extend(_make_group(
            "openai", "OpenAI", cfg.openai_models,
            cfg.openai_base_url, cfg.openai_api_key, "OPENAI_API_KEY",
        ))

        dashscope_key = cfg.dashscope_api_key or cfg.image_api_key
        specs.extend(_make_group(
            "qwen", "通义千问", cfg.dashscope_models,
            cfg.dashscope_llm_base_url, dashscope_key,
            "DASHSCOPE_API_KEY 或 IMAGE_API_KEY",
        ))

        specs.extend(_make_group(
            "moonshot", "Kimi / Moonshot", cfg.moonshot_models,
            cfg.moonshot_base_url, cfg.moonshot_api_key, "MOONSHOT_API_KEY",
        ))
        specs.extend(_make_group(
            "zhipu", "智谱 GLM", cfg.zhipu_models,
            cfg.zhipu_base_url, cfg.zhipu_api_key, "ZHIPU_API_KEY",
        ))
        specs.extend(_make_group(
            "siliconflow", "SiliconFlow", cfg.siliconflow_models,
            cfg.siliconflow_base_url, cfg.siliconflow_api_key, "SILICONFLOW_API_KEY",
        ))

        custom_missing: List[str] = []
        if not (cfg.custom_llm_base_url or "").strip():
            custom_missing.append("CUSTOM_LLM_BASE_URL")
        if not cfg.custom_llm_api_key:
            custom_missing.append("CUSTOM_LLM_API_KEY")
        specs.extend(_make_group(
            "custom", (cfg.custom_llm_label or "自定义兼容接口").strip(),
            cfg.custom_llm_models, cfg.custom_llm_base_url,
            cfg.custom_llm_api_key, "CUSTOM_LLM_API_KEY",
            missing_config=tuple(custom_missing),
        ))

        # 兼容旧配置：裸模型名按 DeepSeek 解析；provider:model 形式可直接补充到对应供应商。
        legacy = (cfg.llm_model or "").strip()
        if legacy and not any(legacy == s.id or legacy == s.model for s in specs):
            provider = "deepseek"
            legacy_model = legacy
            if ":" in legacy:
                provider, legacy_model = legacy.split(":", 1)
                legacy_model = legacy_model.strip()
            provider_defaults = {
                "deepseek": (
                    "DeepSeek", cfg.deepseek_base_url, cfg.deepseek_api_key, "DEEPSEEK_API_KEY",
                    () if cfg.deepseek_api_key else ("DEEPSEEK_API_KEY",),
                ),
                "openai": (
                    "OpenAI", cfg.openai_base_url, cfg.openai_api_key, "OPENAI_API_KEY",
                    () if cfg.openai_api_key else ("OPENAI_API_KEY",),
                ),
                "qwen": (
                    "通义千问", cfg.dashscope_llm_base_url, dashscope_key,
                    "DASHSCOPE_API_KEY 或 IMAGE_API_KEY",
                    () if dashscope_key else ("DASHSCOPE_API_KEY 或 IMAGE_API_KEY",),
                ),
                "moonshot": (
                    "Kimi / Moonshot", cfg.moonshot_base_url, cfg.moonshot_api_key, "MOONSHOT_API_KEY",
                    () if cfg.moonshot_api_key else ("MOONSHOT_API_KEY",),
                ),
                "zhipu": (
                    "智谱 GLM", cfg.zhipu_base_url, cfg.zhipu_api_key, "ZHIPU_API_KEY",
                    () if cfg.zhipu_api_key else ("ZHIPU_API_KEY",),
                ),
                "siliconflow": (
                    "SiliconFlow", cfg.siliconflow_base_url, cfg.siliconflow_api_key, "SILICONFLOW_API_KEY",
                    () if cfg.siliconflow_api_key else ("SILICONFLOW_API_KEY",),
                ),
                "custom": (
                    (cfg.custom_llm_label or "自定义兼容接口").strip(), cfg.custom_llm_base_url,
                    cfg.custom_llm_api_key, "CUSTOM_LLM_API_KEY", tuple(custom_missing),
                ),
            }
            if legacy_model and provider in provider_defaults:
                label, base_url, api_key, key_env, missing = provider_defaults[provider]
                specs.insert(0, ModelSpec(
                    id=f"{provider}:{legacy_model}",
                    provider=provider,
                    provider_label=label,
                    model=legacy_model,
                    base_url=base_url.strip().rstrip("/"),
                    api_key=api_key or "",
                    api_key_env=key_env,
                    missing_config=missing,
                ))

        # 去重，保留配置顺序
        unique: List[ModelSpec] = []
        seen = set()
        for spec in specs:
            if spec.id not in seen:
                seen.add(spec.id)
                unique.append(spec)
        return unique

    def resolve(self, selector: Optional[str] = None, *, require_configured: bool = True) -> ModelSpec:
        raw = (selector if selector is not None else self.cfg.llm_model or "").strip()
        if not raw:
            raise ModelConfigError("未指定 LLM 模型，请检查 LLM_MODEL 配置")

        for spec in self.models:
            if spec.id == raw:
                return self._check(spec, require_configured)

        matches = [spec for spec in self.models if spec.model == raw]
        if len(matches) == 1:
            return self._check(matches[0], require_configured)
        if len(matches) > 1:
            ids = "、".join(spec.id for spec in matches)
            raise ModelConfigError(f"模型名 {raw} 不唯一，请使用完整 ID：{ids}")

        available = "、".join(spec.id for spec in self.models[:8])
        suffix = "…" if len(self.models) > 8 else ""
        raise ModelConfigError(f"未找到模型 {raw}。可选模型：{available}{suffix}")

    @staticmethod
    def _check(spec: ModelSpec, require_configured: bool) -> ModelSpec:
        if require_configured and not spec.configured:
            missing = "、".join(spec.missing_config)
            raise ModelConfigError(
                f"模型 {spec.provider_label} / {spec.model} 尚未配置，"
                f"请在 backend/.env 设置 {missing}"
            )
        return spec

    @property
    def default_spec(self) -> ModelSpec:
        return self.resolve(self.cfg.llm_model, require_configured=False)

    def public_payload(self) -> dict:
        try:
            default = self.default_spec
        except ModelConfigError:
            default = self.models[0] if self.models else None
        default_id = default.id if default else ""
        return {
            "default_model_id": default_id,
            "configured_count": sum(1 for m in self.models if m.configured),
            "models": [m.public_dict(is_default=(m.id == default_id)) for m in self.models],
        }


def get_catalog(cfg: Optional[Settings] = None) -> ModelCatalog:
    return ModelCatalog(cfg or settings)


def resolve_model(selector: Optional[str] = None, *, require_configured: bool = True) -> ModelSpec:
    return get_catalog().resolve(selector, require_configured=require_configured)


def models_payload() -> dict:
    payload = get_catalog().public_payload()
    payload["image_models"] = {
        "generate": settings.image_model,
        "edit": settings.image_edit_model,
        "vision": settings.vision_model,
        "vision_review": settings.vision_review_model,
    }
    return payload
