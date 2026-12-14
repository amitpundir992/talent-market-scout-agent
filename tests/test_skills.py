"""Tests for skill canonicalization and counting."""

import pytest
from scout.analysis.skills import canonicalise, count_skills


class TestCanonicalise:
    """Test skill canonicalization."""
    
    def test_lowercase(self):
        """Should convert to lowercase."""
        assert canonicalise("Python") == "python"
        assert canonicalise("SQL") == "sql"
    
    def test_strip_whitespace(self):
        """Should strip leading/trailing whitespace."""
        assert canonicalise("  python  ") == "python"
    
    def test_strip_punctuation(self):
        """Should strip surrounding punctuation."""
        assert canonicalise("Python!") == "python"
        assert canonicalise("(SQL)") == "sql"
        assert canonicalise("'Tableau'") == "tableau"
    
    def test_preserve_internal_punctuation(self):
        """Should preserve internal punctuation like dots."""
        assert canonicalise("Node.js") == "node.js"
    
    def test_alias_postgres(self):
        """postgres/psql should map to postgresql."""
        assert canonicalise("postgres") == "postgresql"
        assert canonicalise("psql") == "postgresql"
        assert canonicalise("PostgreSQL") == "postgresql"
    
    def test_alias_javascript(self):
        """js should map to javascript."""
        assert canonicalise("js") == "javascript"
        assert canonicalise("JavaScript") == "javascript"
    
    def test_alias_ml(self):
        """ml should map to machine learning."""
        assert canonicalise("ml") == "machine learning"
        assert canonicalise("ML") == "machine learning"
        assert canonicalise("Machine Learning") == "machine learning"
    
    def test_alias_powerbi(self):
        """powerbi should map to power bi."""
        assert canonicalise("powerbi") == "power bi"
        assert canonicalise("PowerBI") == "power bi"
        assert canonicalise("Power BI") == "power bi"
    
    def test_alias_k8s(self):
        """k8s should map to kubernetes."""
        assert canonicalise("k8s") == "kubernetes"
        assert canonicalise("K8s") == "kubernetes"
        assert canonicalise("Kubernetes") == "kubernetes"
    
    def test_alias_react(self):
        """reactjs, react.js should map to react."""
        assert canonicalise("reactjs") == "react"
        assert canonicalise("React.js") == "react"
        assert canonicalise("React") == "react"
    
    def test_no_alias(self):
        """Skills without aliases should remain as-is (lowercase)."""
        assert canonicalise("Tableau") == "tableau"
        assert canonicalise("Excel") == "microsoft excel"  # Has alias
        assert canonicalise("Pandas") == "pandas"


class TestCountSkills:
    """Test skill counting logic."""
    
    def test_empty_list(self):
        """Empty skill lists should return empty results."""
        result = count_skills([])
        assert result == []
    
    def test_single_posting_single_skill(self):
        """Single posting with one skill."""
        result = count_skills([["Python"]])
        assert len(result) == 1
        assert result[0].skill == "python"
        assert result[0].count == 1
        assert result[0].share_of_relevant == 1.0
    
    def test_single_posting_multiple_skills(self):
        """Single posting with multiple skills."""
        result = count_skills([["Python", "SQL", "Tableau"]])
        assert len(result) == 3
        # All have count 1, share 1.0
        for skill_count in result:
            assert skill_count.count == 1
            assert skill_count.share_of_relevant == 1.0
    
    def test_multiple_postings(self):
        """Multiple postings with overlapping skills."""
        skill_lists = [
            ["Python", "SQL"],
            ["Python", "Tableau"],
            ["SQL", "Excel"],
        ]
        result = count_skills(skill_lists, top_n=10)
        
        # Python: 2/3, SQL: 2/3, Tableau: 1/3, Excel: 1/3
        python_count = next(s for s in result if s.skill == "python")
        assert python_count.count == 2
        assert python_count.share_of_relevant == 2 / 3
        
        sql_count = next(s for s in result if s.skill == "sql")
        assert sql_count.count == 2
    
    def test_once_per_posting(self):
        """Each skill should be counted only once per posting."""
        # Posting mentions Python twice - should count once
        skill_lists = [
            ["Python", "python", "SQL"],  # Python duplicated
        ]
        result = count_skills(skill_lists)
        
        python_count = next(s for s in result if s.skill == "python")
        assert python_count.count == 1  # Not 2
    
    def test_alias_merging(self):
        """Aliases should be merged to canonical form."""
        skill_lists = [
            ["postgres", "Python"],
            ["PostgreSQL", "SQL"],
            ["psql", "Tableau"],
        ]
        result = count_skills(skill_lists, top_n=10)
        
        # All postgres variants should be counted as postgresql
        pg_count = next(s for s in result if s.skill == "postgresql")
        assert pg_count.count == 3
        assert pg_count.share_of_relevant == 1.0
    
    def test_case_insensitive_merging(self):
        """Different cases should be merged."""
        skill_lists = [
            ["Python"],
            ["python"],
            ["PYTHON"],
        ]
        result = count_skills(skill_lists)
        
        assert len(result) == 1
        assert result[0].skill == "python"
        assert result[0].count == 3
    
    def test_top_n_limit(self):
        """Should return only top_n skills."""
        skill_lists = [
            ["A", "B", "C"],
            ["A", "B"],
            ["A"],
        ]
        result = count_skills(skill_lists, top_n=2)
        
        assert len(result) == 2
        # Should be A (3), B (2)
        assert result[0].skill == "a"
        assert result[0].count == 3
        assert result[1].skill == "b"
        assert result[1].count == 2
    
    def test_sorted_by_count(self):
        """Results should be sorted by count descending."""
        skill_lists = [
            ["A", "B", "C"],
            ["A", "B"],
            ["A"],
        ]
        result = count_skills(skill_lists, top_n=10)
        
        # A: 3, B: 2, C: 1
        assert result[0].count >= result[1].count >= result[2].count
    
    def test_empty_skills_filtered(self):
        """Empty skill strings should be ignored."""
        skill_lists = [
            ["Python", "", "  ", "SQL"],
        ]
        result = count_skills(skill_lists)
        
        # Should only count Python and SQL
        assert len(result) == 2
        skills = {s.skill for s in result}
        assert skills == {"python", "sql"}
    
    def test_dual_shares(self):
        """Should compute both share_of_relevant and share_of_postings_with_skills."""
        # 10 total relevant postings, but only 5 have skills
        skill_lists = [
            ["Python", "SQL"],    # Posting 1
            ["Python"],           # Posting 2
            ["SQL", "Tableau"],   # Posting 3
            ["Python", "Excel"],  # Posting 4
            ["Tableau"],          # Posting 5
            # 5 more postings with no skills (not in skill_lists)
        ]
        n_total_relevant = 10
        
        result = count_skills(skill_lists, n_total_relevant=n_total_relevant, top_n=10)
        
        # Python appears in 3 of 5 postings with skills
        python_count = next(s for s in result if s.skill == "python")
        assert python_count.count == 3
        assert python_count.share_of_relevant == 3 / 10  # 30% of all relevant
        assert python_count.share_of_postings_with_skills == 3 / 5  # 60% of those with skills
        
        # SQL appears in 2 of 5
        sql_count = next(s for s in result if s.skill == "sql")
        assert sql_count.count == 2
        assert sql_count.share_of_relevant == 2 / 10
        assert sql_count.share_of_postings_with_skills == 2 / 5
