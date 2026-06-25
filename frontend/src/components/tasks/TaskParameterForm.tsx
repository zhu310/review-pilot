import { Button, DatePicker, Form, Input, InputNumber, Select, Space, Switch, Table, Typography } from 'antd'
import dayjs from 'dayjs'
import type { TaskParameterSchema } from '../../types'

const { Text } = Typography

function normalizeInitialValue(schema: TaskParameterSchema[], values: Record<string, unknown>) {
  const initial: Record<string, unknown> = {}
  schema.forEach((param) => {
    const value = values[param.key] ?? param.default_value
    if (param.data_type === 'date' && typeof value === 'string') {
      initial[param.key] = dayjs(value)
    } else if (param.data_type === 'date_range' && value && typeof value === 'object') {
      const range = value as Record<string, string>
      initial[param.key] = [range.start ? dayjs(range.start) : null, range.end ? dayjs(range.end) : null]
    } else if (param.data_type === 'enum_mapping' && value && typeof value === 'object') {
      initial[param.key] = Object.entries(value as Record<string, unknown>).map(([name, score]) => ({ name, score }))
    } else {
      initial[param.key] = value
    }
  })
  return initial
}

export function normalizeParameterValues(schema: TaskParameterSchema[], values: Record<string, unknown>) {
  const payload: Record<string, unknown> = {}
  schema.forEach((param) => {
    const value = values[param.key]
    if (param.data_type === 'date' && value && typeof (value as { format?: unknown }).format === 'function') {
      payload[param.key] = (value as dayjs.Dayjs).format('YYYY-MM-DD')
    } else if (param.data_type === 'date_range' && Array.isArray(value)) {
      payload[param.key] = {
        start: value[0] ? (value[0] as dayjs.Dayjs).format('YYYY-MM-DD') : '',
        end: value[1] ? (value[1] as dayjs.Dayjs).format('YYYY-MM-DD') : '',
      }
    } else if (param.data_type === 'enum_mapping' && Array.isArray(value)) {
      payload[param.key] = Object.fromEntries(
        value.filter((item) => item?.name).map((item) => [item.name, Number(item.score)]),
      )
    } else {
      payload[param.key] = value
    }
  })
  return payload
}

export function TaskParameterForm({ schema, values }: { schema: TaskParameterSchema[]; values: Record<string, unknown> }) {
  if (!schema.length) {
    return <Text type="secondary">当前任务没有场景参数。</Text>
  }
  return (
    <>
      {schema.map((param) => {
        const rules = param.required ? [{ required: true, message: `请填写${param.label}` }] : []
        const label = <span>{param.label}{param.required ? <Text type="danger"> *</Text> : null}</span>
        if (param.data_type === 'date') {
          return <Form.Item key={param.key} label={label} name={param.key} rules={rules}><DatePicker style={{ width: '100%' }} /></Form.Item>
        }
        if (param.data_type === 'date_range') {
          return <Form.Item key={param.key} label={label} name={param.key} rules={rules}><DatePicker.RangePicker style={{ width: '100%' }} /></Form.Item>
        }
        if (param.data_type === 'integer') {
          return <Form.Item key={param.key} label={label} name={param.key} rules={rules}><InputNumber precision={0} style={{ width: '100%' }} /></Form.Item>
        }
        if (param.data_type === 'decimal') {
          return <Form.Item key={param.key} label={label} name={param.key} rules={rules}><InputNumber style={{ width: '100%' }} /></Form.Item>
        }
        if (param.data_type === 'enum') {
          const options = (param.options || []).map((item) => ({ value: item, label: item }))
          return <Form.Item key={param.key} label={label} name={param.key} rules={rules}><Select options={options} /></Form.Item>
        }
        if (param.data_type === 'boolean') {
          return <Form.Item key={param.key} label={label} name={param.key} valuePropName="checked"><Switch /></Form.Item>
        }
        if (param.data_type === 'enum_mapping') {
          return (
            <Form.Item key={param.key} label={label} required={param.required}>
              <Form.List name={param.key} initialValue={(normalizeInitialValue([param], values)[param.key] as unknown[]) || []}>
                {(fields, { add, remove }) => (
                  <Space direction="vertical" className="page-stack">
                    <Table
                      pagination={false}
                      rowKey="key"
                      dataSource={fields}
                      columns={[
                        { title: '枚举项', render: (_, field) => <Form.Item name={[field.name, 'name']} rules={[{ required: true }]}><Input /></Form.Item> },
                        { title: '值', render: (_, field) => <Form.Item name={[field.name, 'score']} rules={[{ required: true }]}><InputNumber style={{ width: '100%' }} /></Form.Item> },
                        { title: '操作', width: 90, render: (_, field) => <Button type="link" danger onClick={() => remove(field.name)}>移除</Button> },
                      ]}
                    />
                    <Button onClick={() => add({ name: '', score: 0 })}>新增映射</Button>
                  </Space>
                )}
              </Form.List>
            </Form.Item>
          )
        }
        return <Form.Item key={param.key} label={label} name={param.key} rules={rules}><Input /></Form.Item>
      })}
    </>
  )
}

export function parameterInitialValues(schema: TaskParameterSchema[], values: Record<string, unknown>) {
  return normalizeInitialValue(schema, values)
}
