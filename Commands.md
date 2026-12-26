mkdir -p ~/sca-lab/{old,new,trees}
cd ~/sca-lab

# 1. Download OLD (5.2.5) jar + pom + sources
mvn dependency:get -Dartifact=org.apache.poi:poi-ooxml:5.2.5:jar -Dtransitive=false
mvn dependency:get -Dartifact=org.apache.poi:poi-ooxml:5.2.5:pom -Dtransitive=false
mvn dependency:get -Dartifact=org.apache.poi:poi-ooxml:5.2.5:jar:sources -Dtransitive=false

# 2. Download NEW (6.0.1) jar + pom + sources
mvn dependency:get -Dartifact=org.apache.poi:poi-ooxml:6.0.1:jar -Dtransitive=false
mvn dependency:get -Dartifact=org.apache.poi:poi-ooxml:6.0.1:pom -Dtransitive=false
mvn dependency:get -Dartifact=org.apache.poi:poi-ooxml:6.0.1:jar:sources -Dtransitive=false

# 3. Copy them from ~/.m2 into your isolated workspace
cp ~/.m2/repository/org/apache/poi/poi-ooxml/5.2.5/* ~/sca-lab/old/
cp ~/.m2/repository/org/apache/poi/poi-ooxml/6.0.1/* ~/sca-lab/new/

# 1. Visual tree (shows hierarchy & conflict winners)
mvn -f old-pom.xml dependency:tree > old-tree.txt
mvn -f new-pom.xml dependency:tree > new-tree.txt

# 2. Flat machine-readable resolved list (best for set diffs: T_old vs T_new)
mvn -f old-pom.xml dependency:list -Dsort=true -DoutputFile=old-list.txt
mvn -f new-pom.xml dependency:list -Dsort=true -DoutputFile=new-list.txt

# 3. Effective POM (resolves parents, properties, and BOMs)
mvn -f new-pom.xml help:effective-pom -Doutput=new-effective-pom.xml

# Quick built-in JDK inspection on a single class (zero external tools)
javap -cp ~/sca-lab/old/poi-ooxml-5.2.5.jar -public org.apache.poi.xssf.usermodel.XSSFWorkbook > old_api.txt
javap -cp ~/sca-lab/new/poi-ooxml-6.0.1.jar -public org.apache.poi.xssf.usermodel.XSSFWorkbook > new_api.txt
diff -u old_api.txt new_api.txt

For the entire JAR at once, japicmp (single CLI JAR) diffs every public/protected class, method signature, return type, field, and annotation between 5.2.5 and 6.0.1 and outputs an HTML/XML report showing binary-incompatible vs source-incompatible changes.

# Blocks POI 6.0.1 (major 61) on Java 11 (major 55), still prints JSON
python3 get-bytecode-version.py new/poi-ooxml-6.0.1.jar --target-java 11

# Passes on Java 17+ and returns non-zero exit code on BLOCK for CI/subagents
python3 get-bytecode-version.py new/poi-ooxml-6.0.1.jar --target-java 17 --strict-exit


python3 diff-jar-api.py old/poi-ooxml-5.2.5.jar new/poi-ooxml-6.0.1.jar --out-dir api-diff

# Inspect removed classes first (highest blast radius)
grep -E '^(public|protected) (class|interface|enum|record|@interface) ' api-diff/removed_symbols.txt | head -n 40

# Filter removals to a package your app actually uses (e.g., XSSF workbook/sheets)
grep -i 'xssf' api-diff/removed_symbols.txt | head -n 40

# Step 1: Isolated build with per-user mvn.cmd and JDK
python3 run_maven_build.py \
  --repo-root /path/to/repo \
  --mvn "C:/tools/apache-maven-3.9.9/bin/mvn.cmd" \
  --jdk-home "C:/jdks/jdk-17" \
  --goal install \
  --json > build_report.json

# Step 2: Intersect using the same JDK's javap
python3 intersect-usage.py api-diff/removed_symbols.txt \
  --repo-root /path/to/repo \
  --jdk-home "C:/jdks/jdk-17" \
  --include-tests \
  --json > usage_report.json

#How Your Agent Should Mitigate Transitive Churn
#Treat removed and version_shifted as candidate JAR pairs: Run get-bytecode-version.py and diff-jar-api.py on each shifted transitive, not just the top-level CVE artifact.
python3 diff-deps-list.py trees/old-list.txt trees/new-list.txt -o trees/deps-diff.json

python3 diff-shifted-apis.py deps-diff.json

python3 japicmp.py \
        --japicmp-jar "$HOME/.m2/repository/com/github/siom79/japicmp/japicmp/0.28.0/japicmp-0.28.0-jar-with-dependencies.jar" \
        --old-jar old/poi-ooxml-5.2.5.jar \
        --new-jar new/poi-ooxml-6.0.1.jar \
        --old-list old-list.txt \
        --new-list new-list.txt \
        --m2-repo "$HOME/.m2/repository" \
        --xml-out api-diff/japicmp-poi-ooxml.xml
OK: api-diff/japicmp-poi-ooxml.xml generated (old_cp_jars=12, new_cp_jars=13)

# 1. Parse XML into structured JSON + intersect-usage.py symbol list
python3 parse-japicmp-xml.py api-diff/japicmp-poi-ooxml.xml \
  --json-out api-diff/japicmp-summary.json \
  --symbols-out api-diff/removed_symbols.txt

# 2. Intersect against your already-built multi-module repo
python3 intersect-usage.py api-diff/removed_symbols.txt \
  --repo-root /path/to/repo \
  --jdk-home /path/to/jdk \
  --include-tests \
  --json > api-diff/usage-intersection.json