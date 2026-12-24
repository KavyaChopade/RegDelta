from datasets import get_dataset_config_names

configs = get_dataset_config_names(
    "opnsrcntrbtrian/sebi-circulars"
)

print(configs)