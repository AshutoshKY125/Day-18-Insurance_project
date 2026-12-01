import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';

import { listCategories, listInsurers, listProducts } from '../api/catalogue.js';
import { Button } from '../components/Button.jsx';
import { EmptyState } from '../components/EmptyState.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { Pagination } from '../components/Pagination.jsx';
import { ProductCard } from '../components/ProductCard.jsx';
import { useApi } from '../hooks/useApi.js';
import { CATEGORY_ORDER } from '../utils/catalogue.js';
import styles from './CataloguePage.module.css';

const PAGE_SIZE = 12;
const MAX_COMPARE = 4;
const SORTS = [
  ['premium_asc', 'Lowest price'],
  ['rating', 'Best rated'],
  ['claim_ratio', 'Best claim settlement'],
  ['premium_desc', 'Highest price'],
  ['name', 'Name'],
];

export function CataloguePage() {
  // Filters live in the URL: shareable, bookmarkable, and the Back button works.
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const category = params.get('category') ?? 'health';
  const filters = {
    category,
    insurer: params.get('insurer') ?? '',
    plan_type: params.get('plan_type') ?? '',
    sort: params.get('sort') ?? 'premium_asc',
    q: params.get('q') ?? '',
    page: Number(params.get('page') ?? 1),
    page_size: PAGE_SIZE,
  };
  const [search, setSearch] = useState(filters.q);
  const [compare, setCompare] = useState([]); // [{ slug, name, category }]

  const categories = useApi((signal) => listCategories({ signal }), []);
  const insurers = useApi((signal) => listInsurers({ signal }), []);
  const products = useApi(
    (signal) => listProducts(filters, { signal }),
    [category, filters.insurer, filters.plan_type, filters.sort, filters.q, filters.page],
  );

  const currentCategory = categories.data?.find((c) => c.key === category);

  /** Change some filters; any change other than the page goes back to page 1. */
  function update(changes) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value === '' || value == null) next.delete(key);
      else next.set(key, String(value));
    }
    if (!('page' in changes)) next.delete('page');
    setParams(next);
  }

  function toggleCompare(product) {
    setCompare((list) => {
      if (list.some((p) => p.slug === product.slug))
        return list.filter((p) => p.slug !== product.slug);
      // Only products of one category can be compared (the rows differ per category).
      const sameCategory = list.filter((p) => p.category === product.category);
      return [
        ...sameCategory,
        { slug: product.slug, name: product.name, category: product.category },
      ].slice(0, MAX_COMPARE);
    });
  }

  const compareInCategory = compare.filter((p) => p.category === category);

  return (
    <>
      <PageHeader
        title="Browse policies"
        lead={
          currentCategory?.description ??
          'Compare insurance plainly: price, claims record and what is really covered.'
        }
      />

      <nav aria-label="Insurance type" className={styles.tabs}>
        {CATEGORY_ORDER.map((key) => {
          const info = categories.data?.find((c) => c.key === key);
          return (
            <button
              key={key}
              type="button"
              className={styles.tab}
              aria-current={key === category ? 'page' : undefined}
              onClick={() => update({ category: key, plan_type: '', insurer: '' })}
            >
              {info?.label ?? key.replace('_', ' ')}
              {info && <span className={styles.count}> ({info.product_count})</span>}
            </button>
          );
        })}
      </nav>

      <form
        className={styles.filters}
        role="search"
        aria-label="Filter policies"
        onSubmit={(e) => {
          e.preventDefault();
          update({ q: search.trim().length >= 2 ? search.trim() : '' });
        }}
      >
        <Field label="Search" className={styles.search}>
          {(p) => (
            <input
              {...p}
              type="search"
              value={search}
              placeholder="Plan or insurer name"
              onChange={(e) => setSearch(e.target.value)}
            />
          )}
        </Field>
        <Field label="Plan type">
          {(p) => (
            <select
              {...p}
              value={filters.plan_type}
              onChange={(e) => update({ plan_type: e.target.value })}
            >
              <option value="">All types</option>
              {currentCategory?.plan_types.map((t) => (
                <option key={t.key} value={t.key}>
                  {t.label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Insurer">
          {(p) => (
            <select
              {...p}
              value={filters.insurer}
              onChange={(e) => update({ insurer: e.target.value })}
            >
              <option value="">All insurers</option>
              {insurers.data?.map((i) => (
                <option key={i.slug} value={i.slug}>
                  {i.name}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Sort by">
          {(p) => (
            <select {...p} value={filters.sort} onChange={(e) => update({ sort: e.target.value })}>
              {SORTS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Button type="submit" variant="secondary" className={styles.searchButton}>
          Search
        </Button>
      </form>

      <div aria-live="polite" aria-busy={products.loading}>
        {products.loading && !products.data && <Loading label="Loading policies…" />}
        {products.error && <ErrorMessage error={products.error} onRetry={products.reload} />}
        {products.data && (
          <>
            <p className={styles.total}>
              {products.data.total} polic{products.data.total === 1 ? 'y' : 'ies'} found
              {products.loading && ' (updating…)'}
            </p>
            {products.data.items.length === 0 ? (
              <EmptyState title="No policies match these filters">
                <Button variant="secondary" onClick={() => setParams({ category })}>
                  Clear filters
                </Button>
              </EmptyState>
            ) : (
              <div className={styles.grid}>
                {products.data.items.map((product) => (
                  <ProductCard
                    key={product.slug}
                    product={product}
                    selected={compare.some((p) => p.slug === product.slug)}
                    compareDisabled={compareInCategory.length >= MAX_COMPARE}
                    onToggleCompare={toggleCompare}
                  />
                ))}
              </div>
            )}
            <Pagination
              page={products.data.page}
              pageSize={products.data.page_size}
              total={products.data.total}
              onChange={(page) => update({ page })}
            />
          </>
        )}
      </div>

      {compareInCategory.length > 0 && (
        <aside className={styles.compareBar} aria-label="Compare selection">
          <p className={styles.compareText}>
            <strong>{compareInCategory.length}</strong> of {MAX_COMPARE} selected:{' '}
            {compareInCategory.map((p) => p.name).join(', ')}
          </p>
          <div className={styles.compareActions}>
            <Button variant="ghost" size="sm" onClick={() => setCompare([])}>
              Clear
            </Button>
            <Button
              size="sm"
              disabled={compareInCategory.length < 2}
              onClick={() =>
                navigate(
                  `/policies/compare?slugs=${compareInCategory.map((p) => p.slug).join(',')}`,
                )
              }
            >
              {compareInCategory.length < 2 ? 'Pick at least 2' : 'Compare now'}
            </Button>
          </div>
        </aside>
      )}
    </>
  );
}
