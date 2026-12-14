/**
 * @fileoverview 零外部依赖 JSON Schema Draft 2020-12 运行时校验器。
 * 动态加载仓库 schemas/*.schema.json 全部契约并执行严格验证。
 */

import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

export const DEFAULT_SCHEMAS_DIR = resolve(__dirname, '../../schemas');

/**
 * 判断值的 JSON Schema 基础类型。
 * @param {unknown} val
 * @param {string} expectedType
 * @returns {boolean}
 */
function matchesType(val, expectedType) {
  switch (expectedType) {
    case 'null':
      return val === null;
    case 'boolean':
      return typeof val === 'boolean';
    case 'string':
      return typeof val === 'string';
    case 'number':
      return typeof val === 'number' && Number.isFinite(val);
    case 'integer':
      return typeof val === 'number' && Number.isInteger(val);
    case 'array':
      return Array.isArray(val);
    case 'object':
      return val !== null && typeof val === 'object' && !Array.isArray(val);
    default:
      return false;
  }
}

/**
 * 深度结构相等判断（用于 const 与 enum 校验）。
 */
function deepEqual(a, b) {
  if (Object.is(a, b)) return true;
  if (typeof a !== typeof b || a === null || b === null) return false;
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return false;
    return a.every((item, idx) => deepEqual(item, b[idx]));
  }
  if (typeof a === 'object' && typeof b === 'object' && !Array.isArray(a) && !Array.isArray(b)) {
    const ka = Object.keys(a);
    const kb = Object.keys(b);
    if (ka.length !== kb.length) return false;
    return ka.every((k) => Object.prototype.hasOwnProperty.call(b, k) && deepEqual(a[k], b[k]));
  }
  return false;
}

/**
 * 解析内部 $ref 引用（支持 #/$defs/... 或 #/definitions/...）。
 */
function resolveRef(ref, rootSchema) {
  if (typeof ref !== 'string' || !ref.startsWith('#/')) {
    throw new Error(`不支持的外部或相对 $ref: ${ref}`);
  }
  const parts = ref.slice(2).split('/').map((s) => s.replace(/~1/g, '/').replace(/~0/g, '~'));
  let cur = rootSchema;
  for (const part of parts) {
    if (cur && typeof cur === 'object' && Object.prototype.hasOwnProperty.call(cur, part)) {
      cur = cur[part];
    } else {
      throw new Error(`无法解析 Schema $ref: ${ref}`);
    }
  }
  return cur;
}

/**
 * 按 JSON Schema Draft 2020-12 校验数据节点。
 * @param {unknown} data
 * @param {object} schema
 * @param {string} [path='$']
 * @param {object} [rootSchema=schema]
 * @param {Array} [errors=[]]
 * @returns {Array<{ path: string, keyword: string, message: string }>}
 */
function validateNode(data, schema, path = '$', rootSchema = schema, errors = []) {
  if (schema === true) return errors;
  if (schema === false) {
    errors.push({ path, keyword: 'false', message: '不允许任何值' });
    return errors;
  }
  if (!schema || typeof schema !== 'object') return errors;

  if (schema.$ref) {
    const resolved = resolveRef(schema.$ref, rootSchema);
    validateNode(data, resolved, path, rootSchema, errors);
  }

  // type 检查
  if (schema.type !== undefined) {
    const allowedTypes = Array.isArray(schema.type) ? schema.type : [schema.type];
    const ok = allowedTypes.some((t) => matchesType(data, t));
    if (!ok) {
      errors.push({
        path,
        keyword: 'type',
        message: `期望类型 ${allowedTypes.join('|')}，实际为 ${data === null ? 'null' : Array.isArray(data) ? 'array' : typeof data}`,
      });
      return errors;
    }
  }

  // const 检查
  if (Object.prototype.hasOwnProperty.call(schema, 'const')) {
    if (!deepEqual(data, schema.const)) {
      errors.push({
        path,
        keyword: 'const',
        message: `必须严格等于常量 ${JSON.stringify(schema.const)}`,
      });
    }
  }

  // enum 检查
  if (Array.isArray(schema.enum)) {
    if (!schema.enum.some((opt) => deepEqual(data, opt))) {
      errors.push({
        path,
        keyword: 'enum',
        message: `值不在枚举允许范围内: ${JSON.stringify(schema.enum)}`,
      });
    }
  }

  // 字符串规则
  if (typeof data === 'string') {
    if (typeof schema.minLength === 'number' && data.length < schema.minLength) {
      errors.push({
        path,
        keyword: 'minLength',
        message: `字符串长度 ${data.length} 小于最小限制 ${schema.minLength}`,
      });
    }
    if (typeof schema.maxLength === 'number' && data.length > schema.maxLength) {
      errors.push({
        path,
        keyword: 'maxLength',
        message: `字符串长度 ${data.length} 超过最大限制 ${schema.maxLength}`,
      });
    }
    if (typeof schema.pattern === 'string') {
      const re = new RegExp(schema.pattern);
      if (!re.test(data)) {
        errors.push({
          path,
          keyword: 'pattern',
          message: `不匹配正则模式 ${schema.pattern}`,
        });
      }
    }
  }

  // 数值规则
  if (typeof data === 'number' && Number.isFinite(data)) {
    if (typeof schema.minimum === 'number' && data < schema.minimum) {
      errors.push({
        path,
        keyword: 'minimum',
        message: `数值 ${data} 小于最小值 ${schema.minimum}`,
      });
    }
    if (typeof schema.exclusiveMinimum === 'number' && data <= schema.exclusiveMinimum) {
      errors.push({
        path,
        keyword: 'exclusiveMinimum',
        message: `数值 ${data} 必须严格大于 ${schema.exclusiveMinimum}`,
      });
    }
    if (typeof schema.maximum === 'number' && data > schema.maximum) {
      errors.push({
        path,
        keyword: 'maximum',
        message: `数值 ${data} 超过最大值 ${schema.maximum}`,
      });
    }
    if (typeof schema.exclusiveMaximum === 'number' && data >= schema.exclusiveMaximum) {
      errors.push({
        path,
        keyword: 'exclusiveMaximum',
        message: `数值 ${data} 必须严格小于 ${schema.exclusiveMaximum}`,
      });
    }
  }

  // 数组规则
  if (Array.isArray(data)) {
    if (typeof schema.minItems === 'number' && data.length < schema.minItems) {
      errors.push({
        path,
        keyword: 'minItems',
        message: `数组元素数 ${data.length} 小于最小限制 ${schema.minItems}`,
      });
    }
    if (typeof schema.maxItems === 'number' && data.length > schema.maxItems) {
      errors.push({
        path,
        keyword: 'maxItems',
        message: `数组元素数 ${data.length} 超过最大限制 ${schema.maxItems}`,
      });
    }
    if (schema.uniqueItems === true) {
      for (let i = 0; i < data.length; i++) {
        for (let j = i + 1; j < data.length; j++) {
          if (deepEqual(data[i], data[j])) {
            errors.push({
              path: `${path}[${j}]`,
              keyword: 'uniqueItems',
              message: `数组存在重复元素 (索引 ${i} 与 ${j})`,
            });
            break;
          }
        }
      }
    }
    if (Array.isArray(schema.prefixItems)) {
      for (let i = 0; i < Math.min(data.length, schema.prefixItems.length); i++) {
        validateNode(data[i], schema.prefixItems[i], `${path}[${i}]`, rootSchema, errors);
      }
    }
    if (schema.items !== undefined) {
      const startIdx = Array.isArray(schema.prefixItems) ? schema.prefixItems.length : 0;
      for (let i = startIdx; i < data.length; i++) {
        validateNode(data[i], schema.items, `${path}[${i}]`, rootSchema, errors);
      }
    }
    if (schema.contains !== undefined) {
      const hasMatch = data.some((item, idx) => validateNode(item, schema.contains, `${path}[${idx}]`, rootSchema, []).length === 0);
      if (!hasMatch) {
        errors.push({ path, keyword: 'contains', message: '数组未包含满足 contains 约束的元素' });
      }
    }
  }

  // 对象规则
  if (data !== null && typeof data === 'object' && !Array.isArray(data)) {
    const entries = Object.entries(data).filter(([, v]) => v !== undefined);
    if (typeof schema.minProperties === 'number' && entries.length < schema.minProperties) {
      errors.push({
        path,
        keyword: 'minProperties',
        message: `对象键数量 ${entries.length} 小于最小限制 ${schema.minProperties}`,
      });
    }
    if (typeof schema.maxProperties === 'number' && entries.length > schema.maxProperties) {
      errors.push({
        path,
        keyword: 'maxProperties',
        message: `对象键数量 ${entries.length} 超过最大限制 ${schema.maxProperties}`,
      });
    }

    if (Array.isArray(schema.required)) {
      for (const reqKey of schema.required) {
        if (!Object.prototype.hasOwnProperty.call(data, reqKey) || data[reqKey] === undefined) {
          errors.push({
            path: `${path}.${reqKey}`,
            keyword: 'required',
            message: `缺少必填字段 ${reqKey}`,
          });
        }
      }
    }

    if (schema.dependentRequired && typeof schema.dependentRequired === 'object') {
      for (const [triggerKey, depKeys] of Object.entries(schema.dependentRequired)) {
        if (Object.prototype.hasOwnProperty.call(data, triggerKey) && data[triggerKey] !== undefined) {
          for (const dk of depKeys) {
            if (!Object.prototype.hasOwnProperty.call(data, dk) || data[dk] === undefined) {
              errors.push({
                path: `${path}.${dk}`,
                keyword: 'dependentRequired',
                message: `存在 ${triggerKey} 时缺少依赖必填字段 ${dk}`,
              });
            }
          }
        }
      }
    }

    const props = schema.properties ?? {};
    const patProps = schema.patternProperties ?? {};
    for (const [k, v] of entries) {
      if (schema.propertyNames && typeof schema.propertyNames === 'object') {
        validateNode(k, schema.propertyNames, `${path}.<key:${k}>`, rootSchema, errors);
      }
      let matched = false;
      if (Object.prototype.hasOwnProperty.call(props, k)) {
        validateNode(v, props[k], `${path}.${k}`, rootSchema, errors);
        matched = true;
      }
      for (const [pat, patSchema] of Object.entries(patProps)) {
        if (new RegExp(pat).test(k)) {
          validateNode(v, patSchema, `${path}.${k}`, rootSchema, errors);
          matched = true;
        }
      }
      if (!matched) {
        if (schema.additionalProperties === false) {
          errors.push({
            path: `${path}.${k}`,
            keyword: 'additionalProperties',
            message: `禁止未定义的额外字段 ${k}`,
          });
        } else if (schema.additionalProperties && typeof schema.additionalProperties === 'object') {
          validateNode(v, schema.additionalProperties, `${path}.${k}`, rootSchema, errors);
        }
      }
    }
  }

  // 组合子关键字
  if (Array.isArray(schema.allOf)) {
    for (const sub of schema.allOf) {
      validateNode(data, sub, path, rootSchema, errors);
    }
  }
  if (Array.isArray(schema.anyOf)) {
    const matched = schema.anyOf.some((sub) => validateNode(data, sub, path, rootSchema, []).length === 0);
    if (!matched) {
      errors.push({ path, keyword: 'anyOf', message: '未满足 anyOf 中任意子 Schema' });
    }
  }
  if (Array.isArray(schema.oneOf)) {
    const matchCount = schema.oneOf.filter((sub) => validateNode(data, sub, path, rootSchema, []).length === 0).length;
    if (matchCount !== 1) {
      errors.push({ path, keyword: 'oneOf', message: `期望恰好满足 1 个 oneOf 分支，实际满足 ${matchCount} 个` });
    }
  }
  if (schema.not !== undefined) {
    if (validateNode(data, schema.not, path, rootSchema, []).length === 0) {
      errors.push({ path, keyword: 'not', message: '违反 not 否定约束' });
    }
  }
  if (schema.if !== undefined) {
    const condOk = validateNode(data, schema.if, path, rootSchema, []).length === 0;
    if (condOk && schema.then !== undefined) {
      validateNode(data, schema.then, path, rootSchema, errors);
    } else if (!condOk && schema.else !== undefined) {
      validateNode(data, schema.else, path, rootSchema, errors);
    }
  }

  return errors;
}

/**
 * 校验任意数据是否满足指定 JSON Schema。
 * @param {unknown} data
 * @param {object} schema
 * @returns {{ valid: boolean, errors: Array<{ path: string, keyword: string, message: string }> }}
 */
export function validateAgainstSchema(data, schema) {
  const errors = validateNode(data, schema, '$', schema, []);
  return {
    valid: errors.length === 0,
    errors,
  };
}

/**
 * 加载 schemas/ 目录下全部 *.schema.json 文件，返回 Map<basename, schemaObject>。
 * @param {string} [schemasDir=DEFAULT_SCHEMAS_DIR]
 * @returns {Map<string, object>}
 */
export function loadAllSchemas(schemasDir = DEFAULT_SCHEMAS_DIR) {
  const files = readdirSync(schemasDir)
    .filter((f) => f.endsWith('.schema.json'))
    .sort();
  const registry = new Map();
  for (const file of files) {
    const raw = readFileSync(join(schemasDir, file), 'utf8');
    const parsed = JSON.parse(raw);
    const shortName = file.replace(/\.schema\.json$/, '');
    registry.set(shortName, parsed);
    registry.set(file, parsed);
  }
  return registry;
}

/**
 * 基于 Schema 注册表校验帧。
 */
export class SchemaRegistry {
  /**
   * @param {string} [schemasDir=DEFAULT_SCHEMAS_DIR]
   */
  constructor(schemasDir = DEFAULT_SCHEMAS_DIR) {
    this.schemasDir = schemasDir;
    this.schemas = loadAllSchemas(schemasDir);
  }

  /**
   * 列出所有已加载的 Schema 短名。
   * @returns {string[]}
   */
  listNames() {
    return [...this.schemas.keys()].filter((k) => !k.endsWith('.schema.json'));
  }

  /**
   * 获取指定 Schema。
   * @param {string} name
   */
  get(name) {
    const s = this.schemas.get(name);
    if (!s) {
      throw new Error(`未找到 Schema: ${name}（已加载: ${this.listNames().join(', ')}）`);
    }
    return s;
  }

  /**
   * 校验指定 Schema 名称对应的载荷。
   * @param {string} name
   * @param {unknown} data
   */
  validate(name, data) {
    return validateAgainstSchema(data, this.get(name));
  }
}
