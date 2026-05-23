# Copyright 2014 AvancOSC - Alfredo de la Fuente
# Copyright 2014 Tecnativa - Pedro M. Baeza
# Copyright 2014 Shine IT - Tony Gu
# Copyright 2017 Tecnativa - David Vidal
# Copyright 2018 Avanzosc S.L. - Daniel Campos
# Copyright 2020 Tecnativa - João Marques
# Copyright 2021 Akretion - Kévin Roche
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import re
from collections import defaultdict
from datetime import datetime
from string import Template

from odoo import api, fields, models
from odoo.exceptions import UserError


class ReferenceMask(Template):
    pattern = r"""\[(?:
                    (?P<escaped>\[) |
                    (?P<named>[^\]]+?)\] |
                    (?P<braced>[^\]]+?)\] |
                    (?P<invalid>)
                    )"""


def extract_token(s):
    pattern = re.compile(r"\[([^\]]+?)\]")
    return set(pattern.findall(s))


def sanitize_reference_mask(self, product, mask):
    main_lang = product._guess_main_lang()
    tokens = extract_token(mask)
    attribute_names = set()
    for line in product.attribute_line_ids:
        attribute_names.add(line.attribute_id.with_context(lang=main_lang).name)
    # Allow [SEQ] token for sequential numbering
    tokens.discard("SEQ")
    if not tokens.issubset(attribute_names):
        raise UserError(
            self.env._('Found unrecognized attribute name in "Variant Reference Mask"')
        )


class ProductTemplate(models.Model):
    _inherit = "product.template"

    code_prefix = fields.Char(
        string="Reference Prefix",
        help="Add prefix to product variant reference (default code)",
    )
    use_sequential_code = fields.Boolean(
        string="Use Sequential Code",
        default=True,
        help="If enabled, variants will use sequential numbering like "
        "PREFIX-001, PREFIX-002, etc. instead of attribute-based codes.",
    )
    sequence_padding = fields.Integer(
        string="Sequence Padding",
        default=3,
        help="Number of digits for the sequential number (e.g., 3 = 001, 002...)",
    )
    reference_mask = fields.Char(
        string="Variant reference mask",
        copy=False,
        store=True,
        compute="_compute_reference_mask",
        inverse="_inverse_reference_mask",
        help="Reference mask for building internal references of a "
        "variant generated from this template.\n"
        "Example:\n"
        "A product named ABC with 2 attributes: Size and Color:\n"
        "Product: ABC\n"
        "Color: Red(r), Yellow(y), Black(b)  #Red, Yellow, Black are "
        "the attribute value, `r`, `y`, `b` are the corresponding code\n"
        "Size: L (l), XL(x)\n"
        "When setting Variant reference mask to `[Color]-[Size]`, the "
        "default code on the variants will be something like `r-l` "
        "`b-l` `r-x` ...\n"
        "If you like, You can even have the attribute name appear more"
        " than once in the mask. Such as,"
        "`fancyA/[Size]~[Color]~[Size]`\n"
        " When saved, the default code on variants will be "
        "something like \n"
        ' `fancyA/l~r~l` (for variant with Color "Red" and Size "L") '
        ' `fancyA/x~y~x` (for variant with Color "Yellow" and Size "XL")'
        '\nNote: make sure characters "[,]" do not appear in your '
        "attribute name\n"
        "Use [SEQ] to insert sequential number (e.g., PREFIX-[SEQ] = PREFIX-001)",
    )

    variant_default_code_error = fields.Text(
        compute="_compute_variant_default_code_error"
    )

    def is_automask(self):
        return bool(
            not self.env.user.has_groups(
                "product_variant_default_code.group_product_default_code_manual_mask"
            )
        )

    @api.depends(
        "code_prefix",
        "attribute_line_ids.value_ids",
        "attribute_line_ids.value_ids.code",
        "attribute_line_ids.value_ids.name",
    )
    def _compute_variant_default_code_error(self):
        automask = self.is_automask()
        for rec in self:
            error_txt = ""
            if not rec.code_prefix and automask:
                error_txt += "Reference Prefix is missing.\n"
            invalid_values = self.attribute_line_ids.value_ids.filtered(
                lambda s: not s.code
            )
            if invalid_values:
                error_txt += (
                    "Following attribute value have an empty code :\n- "
                    + "\n- ".join(invalid_values.mapped("name"))
                )
            if error_txt:
                error_txt = "Default Code can not be computed.\n" + error_txt
            rec.variant_default_code_error = error_txt or False

    @api.depends(
        "code_prefix",
        "attribute_line_ids",
        "attribute_line_ids.attribute_id.name",
    )
    def _compute_reference_mask(self):
        automask = self.is_automask()
        for rec in self:
            if rec.default_code and not rec.code_prefix:
                rec.code_prefix = rec.default_code
            if automask or not rec.reference_mask:
                rec.reference_mask = rec._get_default_mask()
            elif (
                not automask
                and rec.code_prefix
                and rec.code_prefix not in rec.reference_mask
            ):
                rec.reference_mask = rec.code_prefix + rec.reference_mask

    def _inverse_reference_mask(self):
        self._compute_reference_mask()

    def _get_default_mask(self):
        default_reference_separator = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("default_reference_separator")
            or "-"
        )
        # If using sequential code, return prefix with [SEQ] placeholder
        if self.use_sequential_code:
            return (self.code_prefix or "") + default_reference_separator + "[SEQ]"

        # Original behavior: use attribute names
        attribute_names = []
        # Get the attribute name in the main lang format, otherwise we could not
        # match mask with the proper values
        main_lang = self._guess_main_lang()
        for line in self.attribute_line_ids:
            attribute_names.append(
                f"[{line.attribute_id.with_context(lang=main_lang).name}]"
            )
        default_mask = (self.code_prefix or "") + default_reference_separator.join(
            attribute_names
        )
        return default_mask

    def _get_next_variant_sequence(self):
        """Get the next sequence number for a variant of this template."""
        self.ensure_one()
        if not self.code_prefix:
            return 1
        # Find existing variants with sequential codes
        prefix = self.code_prefix
        separator = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("default_reference_separator")
            or "-"
        )
        # Search for products with codes matching the pattern PREFIX-XXX
        pattern = f"{prefix}{separator}"
        existing_codes = self.env["product.product"].search([
            ("product_tmpl_id", "=", self.id),
            ("default_code", "like", f"{pattern}%"),
            ("manual_code", "=", False),
        ]).mapped("default_code")

        if not existing_codes:
            return 1

        # Extract sequence numbers from existing codes
        max_seq = 0
        for code in existing_codes:
            if code and code.startswith(pattern):
                suffix = code[len(pattern):]
                try:
                    seq_num = int(suffix)
                    max_seq = max(max_seq, seq_num)
                except ValueError:
                    continue
        return max_seq + 1

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            product = self.new(vals)
            if (
                not vals.get("reference_mask")
                and product.attribute_line_ids
                or not self.env.user.has_groups(
                    "product_variant_default_code.group_product_default_code_manual_mask"
                )
            ):
                vals["reference_mask"] = product._get_default_mask()
            elif vals.get("reference_mask"):
                sanitize_reference_mask(self, product, vals["reference_mask"])
        return super().create(vals_list)

    @api.model
    def _guess_main_lang(self):
        """Used by get_rendered_default_code()"""
        english = self.env.ref("base.lang_en")
        if english.active:
            return english.code
        else:
            # Naive/simple implementation:
            # you may inherit to override it in your custom code
            # to return the language code of your choice
            return self.env["res.lang"].search([], limit=1).code

    @api.depends(
        "product_variant_ids", "product_variant_ids.default_code", "code_prefix"
    )
    def _compute_default_code(self):
        super()._compute_default_code()
        if self.env["ir.config_parameter"].get_param(
            "product_variant_default_code.prefix_as_default_code"
        ):
            unique_variants = self.filtered(
                lambda template: len(template.product_variant_ids) == 1
            )
            for template in self - unique_variants:
                template.default_code = template.code_prefix
        return True


class ProductProduct(models.Model):
    _inherit = "product.product"

    manual_code = fields.Boolean(string="Manual Reference", default=False)
    variant_sequence = fields.Integer(
        string="Variant Sequence",
        default=0,
        help="Sequence number for this variant within the product template",
    )
    default_code = fields.Char(
        compute="_compute_default_code",
        inverse="_inverse_default_code",
        readonly=False,
        store=True,
    )

    _sql_constraints = [
        (
            "default_code_uniq",
            "unique(default_code, active)",
            "The Internal Reference (default_code) must be unique!",
        ),
    ]

    @api.depends(
        "product_tmpl_id.reference_mask",
        "product_tmpl_id.use_sequential_code",
        "product_tmpl_id.sequence_padding",
        "product_tmpl_id.code_prefix",
        "variant_sequence",
        "product_template_attribute_value_ids.attribute_id.code",
        "product_template_attribute_value_ids.product_attribute_value_id.code",
    )
    def _compute_default_code(self):
        self.env.cr.flush()  # https://github.com/odoo/odoo/blob/16.0/odoo/models.py#L5592
        for rec in self:
            if not rec.manual_code:
                rec.default_code = rec._generate_default_code()

    def _inverse_default_code(self):
        for rec in self:
            rec.manual_code = bool(rec.default_code)

    @api.model_create_multi
    def create(self, vals_list):
        """Assign sequence number to variants on creation."""
        records = super().create(vals_list)
        for rec in records:
            if rec.product_tmpl_id.use_sequential_code and not rec.manual_code:
                if not rec.variant_sequence:
                    rec.variant_sequence = rec.product_tmpl_id._get_next_variant_sequence()
        return records

    def _generate_default_code(self):
        tmpl = self.product_tmpl_id
        ICP = self.env["ir.config_parameter"].sudo()

        # Get configuration parameters
        mask = ICP.get_param("product_variant_default_code.default_code_mask") or ""
        separator = ICP.get_param("product_variant_default_code.default_separator") or ICP.get_param("default_reference_separator") or "-"
        padding = int(ICP.get_param("product_variant_default_code.seq_padding") or 3)
        include_year = ICP.get_param("product_variant_default_code.include_year")
        include_month = ICP.get_param("product_variant_default_code.include_month")
        include_category = ICP.get_param("product_variant_default_code.include_category")
        include_attributes = ICP.get_param("product_variant_default_code.include_attributes")

        # If a mask is defined in settings, use it
        if mask:
            return self._generate_code_from_mask(mask, separator, padding)

        # If using sequential code mode (legacy behavior)
        if tmpl.use_sequential_code:
            if not tmpl.code_prefix:
                return None

            # Build code parts
            parts = [tmpl.code_prefix]

            # Add year if configured
            if include_year:
                parts.append(datetime.now().strftime("%y"))

            # Add month if configured
            if include_month:
                parts.append(datetime.now().strftime("%m"))

            # Add category code if configured
            if include_category and tmpl.categ_id:
                categ_code = self._get_category_code()
                if categ_code:
                    parts.append(categ_code)

            # Add attribute codes if configured
            if include_attributes:
                attr_code = self._get_attribute_codes()
                if attr_code:
                    parts.append(attr_code)

            # Add sequence number
            padding = tmpl.sequence_padding or padding
            seq_num = self.variant_sequence
            if not seq_num:
                seq_num = tmpl._get_next_variant_sequence()
                self.variant_sequence = seq_num
            parts.append(str(seq_num).zfill(padding))

            return separator.join(parts)

        # Original attribute-based code generation
        value_codes = tmpl.attribute_line_ids.value_ids.mapped("code")
        if (not self.code_prefix and tmpl.is_automask()) or not all(
            value_codes
        ):
            return None
        elif not tmpl.reference_mask:
            return None
        else:
            product_attrs = defaultdict(str)
            reference_mask = ReferenceMask(tmpl.reference_mask)
            main_lang = tmpl._guess_main_lang()
            for attr in self.product_template_attribute_value_ids:
                value = attr.product_attribute_value_id
                attr_name = value.attribute_id.with_context(lang=main_lang).name
                if value.attribute_id.code:
                    product_attrs[attr_name] += value.attribute_id.code
                if value.code:
                    product_attrs[attr_name] += value.code
            default_code = reference_mask.safe_substitute(product_attrs)
            return default_code

    def _generate_code_from_mask(self, mask, separator, padding):
        """Generate code using a custom mask from settings."""
        tmpl = self.product_tmpl_id
        now = datetime.now()

        # Get sequence number
        seq_num = self.variant_sequence
        if not seq_num:
            seq_num = tmpl._get_next_variant_sequence()
            self.variant_sequence = seq_num

        # Build replacements dictionary
        replacements = {
            "{PREFIX}": tmpl.code_prefix or "",
            "{YEAR}": now.strftime("%Y"),
            "{YEAR2}": now.strftime("%y"),
            "{MONTH}": now.strftime("%m"),
            "{DAY}": now.strftime("%d"),
            "{SEQ}": str(seq_num).zfill(padding),
            "{ATTR}": self._get_attribute_codes() or "",
            "{CATEG}": self._get_category_code() or "",
            "{SEP}": separator,
        }

        # Apply replacements
        code = mask
        for placeholder, value in replacements.items():
            code = code.replace(placeholder, value)

        # Clean up multiple separators
        while separator + separator in code:
            code = code.replace(separator + separator, separator)

        # Remove leading/trailing separators
        code = code.strip(separator)

        return code if code else None

    def _get_attribute_codes(self):
        """Get concatenated attribute value codes."""
        codes = []
        for attr in self.product_template_attribute_value_ids:
            value = attr.product_attribute_value_id
            if value.code:
                codes.append(value.code)
        return "".join(codes) if codes else ""

    def _get_category_code(self):
        """Get category code (first 3 chars of category name or custom field)."""
        tmpl = self.product_tmpl_id
        if tmpl.categ_id:
            # Check if category has a code field
            if hasattr(tmpl.categ_id, 'code') and tmpl.categ_id.code:
                return tmpl.categ_id.code
            # Otherwise use first 3 characters of name
            return tmpl.categ_id.name[:3].upper() if tmpl.categ_id.name else ""
        return ""


class ProductAttribute(models.Model):
    _inherit = "product.attribute"

    code = fields.Char(
        string="Attribute Code",
    )

    _sql_constraints = [
        ("number_uniq", "unique(name)", "Attribute Name must be unique!")
    ]


class ProductAttributeValue(models.Model):
    _inherit = "product.attribute.value"

    code = fields.Char(
        string="Attribute Value Code",
        compute="_compute_code",
        readonly=False,
        store=True,
    )

    @api.depends("code", "name")
    def _compute_code(self):
        for rec in self:
            if rec.name and not rec.code:
                rec.code = rec.name[:2]
