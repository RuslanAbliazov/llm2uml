package demo;

public class Gamma {

    // Внутренний класс
    class InnerGamma {

        class InnerInnerGamma {
            public InnerGamma getIGamma() {
                return InnerGamma.this;
            }
        }

        public Gamma getGamma() {
            return Gamma.this;
        }
    }
}
