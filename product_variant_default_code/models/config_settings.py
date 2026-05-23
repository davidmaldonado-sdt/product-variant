# Copyright 2017 Tecnativa - David Vidal
# Copyright 2020 Tecnativa - João Marques
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, fields, models


class BaseConfiguration(models.TransientModel):
    _inherit = "res.config.settings"

    group_product_default_code_manual_mask = fields.Boolean(
        string="Product Default Code Manual Mask",
        default=False,
        help="Set behaviour of codes. Default: Automask"
        " (depends on variant use: "
        "see Sales/Purchases configuration)",
        implied_group="product_variant_default_code"
        ".group_product_default_code_manual_mask",
    )

    prefix_as_default_code = fields.Boolean(
        string="Reference Prefix as default Reference",
        default=False,
        config_parameter="product_variant_default_code.prefix_as_default_code",
    )

    # New configuration fields for flexible code generation
    default_code_mask = fields.Char(
        string="Default Code Mask",
        default="",
        config_parameter="product_variant_default_code.default_code_mask",
        help="Mask for generating variant codes. Available placeholders:\n"
        "{PREFIX} - Product template code prefix\n"
        "{YEAR} - Current year (4 digits)\n"
        "{YEAR2} - Current year (2 digits)\n"
        "{MONTH} - Current month (2 digits)\n"
        "{DAY} - Current day (2 digits)\n"
        "{SEQ} - Sequential number\n"
        "{ATTR} - Attribute codes\n"
        "{CATEG} - Category code\n"
        "Example: {PREFIX}-{YEAR2}{MONTH}-{SEQ} = ABC-2412-001",
    )

    default_code_separator = fields.Char(
        string="Code Separator",
        default="-",
        config_parameter="product_variant_default_code.default_separator",
        help="Separator used between code parts (default: -)",
    )

    default_code_seq_padding = fields.Integer(
        string="Sequence Padding",
        default=3,
        config_parameter="product_variant_default_code.seq_padding",
        help="Number of digits for sequential number (default: 3 = 001)",
    )

    default_code_include_year = fields.Boolean(
        string="Include Year in Code",
        default=False,
        config_parameter="product_variant_default_code.include_year",
        help="Include current year in the generated code",
    )

    default_code_include_month = fields.Boolean(
        string="Include Month in Code",
        default=False,
        config_parameter="product_variant_default_code.include_month",
        help="Include current month in the generated code",
    )

    default_code_include_category = fields.Boolean(
        string="Include Category Code",
        default=False,
        config_parameter="product_variant_default_code.include_category",
        help="Include product category code in the generated code",
    )

    default_code_include_attributes = fields.Boolean(
        string="Include Attribute Codes",
        default=False,
        config_parameter="product_variant_default_code.include_attributes",
        help="Include attribute value codes in the generated code",
    )
